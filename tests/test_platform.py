"""
Verification Test for AI Agent Platform.

Ikki qismdan iborat:
  * OFFLINE testlar — tarmoq va API kalitisiz ishlaydi. Asboblar, tool-call
    parseri, provayder xabar konvertorlari, model tanlash va baholash mantiqi.
  * ONLINE testlar — `--online` bayrog'i bilan ishga tushiriladi, haqiqiy API
    chaqiruvlarini talab qiladi.

Ishga tushirish:
    python3 test_platform.py            # faqat offline (tez, kvota sarflamaydi)
    python3 test_platform.py --online   # + haqiqiy model chaqiruvlari
"""
import sys
import json
import shutil
import asyncio
import tempfile
import os
import atexit
from pathlib import Path

# The upstream offline suite assumed real configured providers and wrote runtime
# state to the checkout. Give it deterministic, non-network fixtures instead.
if "--online" not in sys.argv:
    _offline_root = tempfile.TemporaryDirectory(prefix="ant-platform-tests-")
    atexit.register(_offline_root.cleanup)
    for _name, _folder in (("ANT_DATA_DIR", "data"), ("ANT_WORKSPACE_DIR", "scratch"),
                           ("PROJECTS_BASE_DIR", "projects")):
        os.environ[_name] = str(Path(_offline_root.name) / _folder)
    for _key in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        os.environ[_key] = "offline-test-placeholder"

# Skript sifatida ishga tushirilganda ham paket topilsin
# (`python tests/test_platform.py`). pytest'da bu allaqachon ishlaydi.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ant_colony.config import MODELS_CATALOG, AGENT_CONFIG, PROVIDERS
from ant_colony.runtime.tools import (
    write_file, read_file, edit_file, list_files, list_dir, execute_python,
    calculate, run_shell_command, execute_tool, get_tool_schemas,
    render_tool_guide, set_active_project_dir, AVAILABLE_TOOLS,
)
from ant_colony.core.agent_loop import parse_text_tool_calls, split_reasoning, _compact_message_history, _project_snapshot
from ant_colony.llm.client import _to_openai_messages, _to_gemini_payload, build_fallback_chain
from ant_colony.core.agent_engine import (
    sanitize_slug, select_specialist_role, extract_json_block, extract_score, plan_quality_issues,
    is_code_creation_intent,
)
from ant_colony.core.skill_matrix import skill_matrix
from ant_colony.llm.models_hub import models_hub
from ant_colony.llm.prompt_cache import prompt_cache
from ant_colony.runtime.run_history import RunHistory
from ant_colony.providers.registry import get_provider

PASSED = 0
FAILED = []


def check(name: str, condition: bool, detail: str = ""):
    global PASSED
    if condition:
        PASSED += 1
        print(f"  ✓ {name}")
    else:
        FAILED.append(f"{name} — {detail}")
        print(f"  ✗ {name}  {detail}")


# ---------------------------------------------------------------- OFFLINE

def test_tools():
    print("\n=== 1. Asboblar (fayl tizimi, papkalar, xavfsizlik) ===")
    with tempfile.TemporaryDirectory() as tmp:
        set_active_project_dir(Path(tmp))

        r = write_file("index.html", "<h1>Salom</h1>")
        check("write_file ildizga yozadi", r["success"] and Path(tmp, "index.html").exists())

        # Eng muhim tuzatish: papka ichidagi yo'llar
        r = write_file("src/utils/helpers.py", "def add(a, b):\n    return a + b\n")
        check("write_file papka ichiga yozadi (src/utils/...)",
              r["success"] and Path(tmp, "src/utils/helpers.py").exists(),
              f"got path={r.get('path')}")
        check("write_file to'g'ri nisbiy yo'lni qaytaradi",
              r.get("filename") == "src/utils/helpers.py", f"got {r.get('filename')}")
        check("write_file Python sintaksisini tekshiradi",
              "to'g'ri" in (r.get("syntax_check") or ""), str(r.get("syntax_check")))

        r = write_file("bad.py", "def broken(:\n")
        check("write_file buzuq sintaksis haqida ogohlantiradi",
              "SyntaxError" in (r.get("syntax_check") or ""))

        # Yo'ldan chiqishga urinish loyiha papkasida qolishi kerak
        r = write_file("../../../tmp/evil_escape.txt", "x")
        check("write_file yo'ldan chiqishni bloklaydi",
              r["success"] and Path(r["path"]).resolve().is_relative_to(Path(tmp).resolve()),
              f"path={r.get('path')}")

        r = read_file("src/utils/helpers.py")
        check("read_file papka ichidan o'qiydi", r["success"] and "def add" in r["content"])

        r = edit_file("src/utils/helpers.py", "a + b", "a + b + 0")
        check("edit_file matnni almashtiradi", r["success"])
        check("edit_file natijasi diskda", "a + b + 0" in Path(tmp, "src/utils/helpers.py").read_text())

        r = edit_file("src/utils/helpers.py", "YO'Q_MATN", "x")
        check("edit_file topilmagan matnda tushunarli xato beradi",
              not r["success"] and "topilmadi" in r["error"])

        r = list_dir()
        paths = {e["path"] for e in r["entries"]}
        check("list_dir papka ichidagi fayllarni ko'radi", "src/utils/helpers.py" in paths, str(paths))

        r = list_files()
        names = {f["name"] for f in r["files"]}
        check("list_files papka yo'llarini saqlaydi", "src/utils/helpers.py" in names, str(names))

        r = execute_python("print(sum(i*i for i in range(1, 11)))")
        check("execute_python ishlaydi", r["success"] and r["stdout"].strip() == "385", str(r))

        r = execute_python("def x(:\n  pass")
        check("execute_python sintaksisni oldindan tekshiradi",
              not r["success"] and "SyntaxError" in r["stderr"])

        r = calculate("sqrt(144) + 3**2")
        check("calculate ishlaydi", r["success"] and r["result"] == 21.0, str(r))

        r = calculate("__import__('os').system('echo hack')")
        check("calculate xavfli kodni bloklaydi", not r["success"])

        r = run_shell_command("echo hello")
        check("run_shell_command ishlaydi", r["success"] and "hello" in r["stdout"])

        r = run_shell_command("rm -rf /")
        check("run_shell_command halokatli buyruqni bloklaydi",
              not r["success"] and r.get("blocked") is True, str(r))


def test_tool_dispatch():
    print("\n=== 2. Asbob dispatcher va sxemalar ===")
    schemas = get_tool_schemas()
    check("har bir asbobda sxema bor", len(schemas) == len(AVAILABLE_TOOLS))
    check("sxemalar JSON'ga aylanadi (func kaliti yo'q)",
          "func" not in json.dumps(schemas))
    for s in schemas:
        check(f"`{s['name']}` sxemasi to'g'ri",
              s["parameters"].get("type") == "object" and "properties" in s["parameters"])

    r = execute_tool("yoq_bunday_asbob", {})
    check("noma'lum asbob tushunarli xato beradi", not r["success"] and "yo'q" in r["error"])

    r = execute_tool("write_file", {"filename": "x.txt"})
    check("yetishmayotgan argument aniqlanadi",
          not r["success"] and "content" in r["error"], str(r))

    with tempfile.TemporaryDirectory() as tmp:
        set_active_project_dir(Path(tmp))
        r = execute_tool("write_file", {"filename": "a.txt", "content": "hi", "qoshimcha": 1})
        check("keraksiz argument filtrlanadi (TypeError bo'lmaydi)", r["success"], str(r))

    guide = render_tool_guide()
    check("tool guide barcha asboblarni sanaydi",
          all(f"`{n}`" in guide for n in AVAILABLE_TOOLS))
    check("tool guide chaqirish formatini ko'rsatadi", "```tool_call" in guide)


def test_tool_call_parsing():
    print("\n=== 3. Matndan tool-call ajratish (native calling zaxirasi) ===")
    text = (
        "Faylni yozaman.\n"
        '```tool_call\n{"tool": "write_file", "params": {"filename": "a.py", "content": "print(1)"}}\n```\n'
        "Keyin ishga tushiraman.\n"
        '```json\n{"tool": "execute_python", "params": {"code": "print(2)"}}\n```\n'
    )
    calls, clean = parse_text_tool_calls(text)
    check("bir xabardan bir NECHTA chaqiruv ajratiladi", len(calls) == 2, f"got {len(calls)}")
    check("birinchi chaqiruv to'g'ri", calls[0]["name"] == "write_file" and calls[0]["arguments"]["filename"] == "a.py")
    check("ikkinchi chaqiruv to'g'ri", calls[1]["name"] == "execute_python")
    check("bloklar matndan olib tashlanadi", "tool_call" not in clean and "Keyin ishga tushiraman" in clean)

    # Yassi (flat) format — ba'zi modellar shunday qaytaradi
    flat = '```tool_call\n{"tool": "read_file", "filename": "b.py"}\n```'
    calls, _ = parse_text_tool_calls(flat)
    check("yassi argument formati qo'llanadi",
          len(calls) == 1 and calls[0]["arguments"].get("filename") == "b.py", str(calls))

    # Mavjud bo'lmagan asbob e'tiborga olinmaydi
    calls, _ = parse_text_tool_calls('```tool_call\n{"tool": "hack_system", "params": {}}\n```')
    check("mavjud bo'lmagan asbob rad etiladi", len(calls) == 0)

    # Buzuq JSON dasturni yiqitmasligi kerak
    calls, _ = parse_text_tool_calls('```tool_call\n{"tool": "write_file", broken\n```')
    check("buzuq JSON xavfsiz o'tkazib yuboriladi", len(calls) == 0)

    reasoning, clean = split_reasoning("<think>ichki fikr</think>Yakuniy javob")
    check("<think> bloki ajratiladi", reasoning == "ichki fikr" and clean == "Yakuniy javob")

    history = [{"role": "system", "content": "qoidalar"}, {"role": "user", "content": "vazifa"}]
    history.extend({"role": "tool", "content": "x" * 2000, "tool_call_id": str(i)} for i in range(8))
    saved = _compact_message_history(history, 1000)
    check("eski tool natijalari token uchun ixchamlanadi",
          saved > 0 and len(history[2]["content"]) < 800, str(saved))

    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "package.json").write_text('{"scripts":{"test":"vitest","build":"vite build"}}', encoding="utf-8")
        Path(tmp, "src").mkdir()
        Path(tmp, "src", "main.py").write_text("print('ok')", encoding="utf-8")
        snapshot = _project_snapshot(Path(tmp))
        check("agent loyiha snapshotini ish boshlashdan oldin oladi",
              "package.json" in snapshot and "src/main.py" in snapshot, snapshot)
        check("agent loyiha buyruqlarini snapshotda ko'radi",
              "Node.js scripts: build, test" in snapshot, snapshot)


def test_message_conversion():
    print("\n=== 4. Provayderlar o'rtasida xabar konvertatsiyasi ===")
    canonical = [
        {"role": "system", "content": "Siz agentsiz"},
        {"role": "user", "content": "Fayl yoz"},
        {"role": "assistant", "content": "Yozaman",
         "tool_calls": [{"id": "c1", "name": "write_file", "arguments": {"filename": "a.py", "content": "x"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "write_file", "content": '{"success": true}'},
    ]

    oa = _to_openai_messages(canonical)
    check("OpenAI: system saqlanadi", oa[0]["role"] == "system")
    check("OpenAI: tool_calls to'g'ri shaklda",
          oa[2]["tool_calls"][0]["function"]["name"] == "write_file")
    check("OpenAI: arguments JSON satr",
          isinstance(oa[2]["tool_calls"][0]["function"]["arguments"], str))
    check("OpenAI: tool javobi id bilan bog'lanadi", oa[3]["tool_call_id"] == "c1")

    contents, system_text = _to_gemini_payload(canonical)
    check("Gemini: systemInstruction ajratiladi", system_text == "Siz agentsiz")
    check("Gemini: system `contents` ichiga tushmaydi",
          all("Siz agentsiz" not in json.dumps(c) for c in contents))
    flat = json.dumps(contents)
    check("Gemini: functionCall yasaladi", "functionCall" in flat)
    check("Gemini: functionResponse yasaladi", "functionResponse" in flat)
    check("Gemini: rollar faqat user/model", all(c["role"] in ("user", "model") for c in contents))

    # Ketma-ket bir xil rollar birlashtirilishi kerak
    contents, _ = _to_gemini_payload([
        {"role": "user", "content": "a"}, {"role": "user", "content": "b"}
    ])
    check("Gemini: ketma-ket bir xil rollar birlashadi", len(contents) == 1 and len(contents[0]["parts"]) == 2)


def _a_free_model() -> str:
    """
    Sinovlar uchun mavjud bepul model id si.

    Katalog o'zgaruvchan (provayderlar qo'shiladi, yopiladi), shuning uchun
    testlarda model id sini qattiq yozib qo'yish mo'rt bo'ladi — 2026-08-25 da
    aynan shu sabab ikkita test yiqilgan edi.
    """
    return next(
        m["id"] for m in MODELS_CATALOG
        if m.get("is_free") and models_hub.is_provider_configured(m["provider"])
    )


def test_alibaba_model_studio_provider():
    print("\n=== 5. Alibaba Token Plan provideri ===")
    provider = get_provider("alibaba_token_plan")
    check("Alibaba Token Plan registryda bor", provider is not None)
    check("Alibaba OpenAI Chat driveridan foydalanadi",
          provider and provider["driver"] == "openai_chat")
    check("Alibaba Token Plan endpointi rasmiy URLga bog'langan",
          provider and provider["base_url"].endswith("/compatible-mode/v1"))
    check("Alibaba Token Plan haqiqiy Chat Completions so'rovi bilan tekshiriladi",
          provider and provider.get("test_path") == "/chat/completions"
          and provider.get("test_method") == "POST")
    check("Alibaba Token Plan env provideri runtimega ulangan",
          "alibaba_token_plan" in PROVIDERS)

    expected_models = {
        "qwen3.8-max", "qwen3.7-plus", "qwen3.7-max", "qwen3.6-flash",
        "deepseek-v4-pro-0813", "deepseek-v4-pro", "deepseek-v4-flash-0731", "glm-5.2",
    }
    actual_models = {
        model["id"] for model in MODELS_CATALOG
        if model["provider"] == "alibaba_token_plan"
    }
    check("Alibaba text/reasoning modellari katalogda", expected_models <= actual_models,
          str(expected_models - actual_models))


def test_fallback_chain():
    print("\n=== 5. Sog'liqqa asoslangan zaxira zanjiri ===")
    primary = _a_free_model()
    # "O'lik" model primary'dan BOSHQA bo'lishi shart — aks holda test
    # o'zining asosiy modelini o'chirib, o'zi yiqiladi.
    dead = next(
        m["id"] for m in MODELS_CATALOG
        if m["id"] != primary
        and m.get("is_free")
        and models_hub.is_provider_configured(m["provider"])
    )
    saved = dict(models_hub.stats[dead])
    try:
        models_hub.stats[dead]["status"] = "error"
        chain = build_fallback_chain(primary)
        check("zanjir asosiy modeldan boshlanadi", chain[0] == primary, str(chain[:2]))
        check("ishlamayotgan model zanjirdan chiqariladi", dead not in chain, str(chain))
        check("zanjir cheklangan uzunlikda", 1 < len(chain) <= 4, str(len(chain)))
        check("zanjirda takror yo'q", len(chain) == len(set(chain)))
    finally:
        models_hub.stats[dead].update(saved)


def test_model_selection():
    print("\n=== 6. Model tanlash: sog'liq + izlanish ===")
    role = "backend_engineer"
    chosen = skill_matrix.get_best_model_for_role(role, explore=False)
    check("rol uchun model tanlanadi", chosen in skill_matrix.matrix["models"], chosen)
    check("tanlov diskka yozilgan holatda saqlanadi",
          skill_matrix.matrix["role_assignments"][role] == chosen)

    # Ishlamayotgan modellar chetlatilishi kerak
    healthy = _a_free_model()
    originals = {k: dict(v) for k, v in models_hub.stats.items()}
    try:
        for m_id in models_hub.stats:
            if m_id != healthy:
                models_hub.stats[m_id]["status"] = "rate_limited"
        models_hub.stats[healthy]["status"] = "online"
        picked = skill_matrix.get_best_model_for_role(role, explore=False)
        check("faqat sog'lom model tanlanadi", picked == healthy, picked)
    finally:
        for k, v in originals.items():
            models_hub.stats[k].update(v)

    # Izlanish: 40 urinishda kamida ikki xil model chiqishi kerak
    picks = {skill_matrix.get_best_model_for_role(role, explore=True) for _ in range(40)}
    check("izlanish bir nechta modelni sinaydi (greedy qotib qolmaydi)",
          len(picks) > 1, f"picks={picks}, epsilon={AGENT_CONFIG['exploration_rate']}")


def test_scoring():
    print("\n=== 7. Signal asosidagi baholash ===")
    good = skill_matrix.score_from_signals(qa_score=95, files_written=3, tool_calls=6, tool_failures=0)
    bad = skill_matrix.score_from_signals(qa_score=95, files_written=0, tool_calls=0, tool_failures=0)
    check("fayl yozgan agent yuqori ball oladi", good["score"] >= 90, str(good))
    check("fayl yozmagan agent QA 95 bergan bo'lsa ham past ball oladi",
          bad["score"] < 75, str(bad))
    check("baho tarkibi ko'rinadi", set(good["breakdown"]) == {"qa", "artifacts", "execution"})

    failing = skill_matrix.score_from_signals(qa_score=90, files_written=2, tool_calls=10, tool_failures=8)
    check("asbob xatolari ballni pasaytiradi", failing["score"] < good["score"], str(failing))

    errored = skill_matrix.score_from_signals(qa_score=None, files_written=0, tool_calls=0, had_error=True)
    check("xatolik bilan tugagan ish eng past ballga tushadi", errored["score"] <= 55, str(errored))

    limited = skill_matrix.score_from_signals(qa_score=85, files_written=2, tool_calls=5,
                                             tool_failures=0, hit_step_limit=True)
    normal = skill_matrix.score_from_signals(qa_score=85, files_written=2, tool_calls=5, tool_failures=0)
    check("qadam limitiga urilish jarima olib keladi", limited["score"] < normal["score"])


def test_orchestration_helpers():
    print("\n=== 8. Orkestratsiya yordamchilari ===")
    check("slug tozalanadi va stopword tashlanadi",
          sanitize_slug("Menga kalkulyator uchun HTML sahifa yasab ber") == "kalkulyator_html_sahifa",
          sanitize_slug("Menga kalkulyator uchun HTML sahifa yasab ber"))
    check("bo'sh matndan ham slug chiqadi", len(sanitize_slug("!!!")) > 0)

    check("frontend vazifasi frontend rolga ketadi",
          select_specialist_role("HTML va CSS bilan responsive landing sahifa") == "frontend_architect")
    check("backend vazifasi backend rolga ketadi",
          select_specialist_role("FastAPI REST API endpoint yoz") == "backend_engineer")
    check("baza vazifasi database rolga ketadi",
          select_specialist_role("PostgreSQL schema va migration tayyorla") == "database_architect")
    check("algoritm vazifasi algorithm rolga ketadi",
          select_specialist_role("Graf algoritmi murakkabligini optimallashtir") == "algorithm_solver")
    check("noma'lum vazifa uchun zaxira rol bor",
          select_specialist_role("qwerty zxcvb") == "backend_engineer")
    check("UZ: HTML/CSS va localhost so'rovi execution oqimiga tushadi",
          is_code_creation_intent("HTML + CSS da svetafor animatsiyasini tayyorlab ber va localhostda run qil"))
    check("UZ: oddiy savol execution oqimiga tushmaydi",
          not is_code_creation_intent("Qanday qilib HTML yozaman?"))
    # Ko'p tilli regressiya: shu vazifa uch tilda ham kod loyihasi sifatida tanilishi shart.
    check("RU: 'сделай светофор на html/css и запусти на localhost' → code_project",
          is_code_creation_intent("Сделай мне анимацию светофора на HTML/CSS и запусти на localhost, дай ссылку"))
    check("RU: 'нужен лендинг на React' → code_project",
          is_code_creation_intent("Нужен лендинг на React с анимацией"))
    check("RU: 'что такое html?' → suhbat",
          not is_code_creation_intent("Что такое html?"))
    check("EN: 'build me a traffic light animation in html/css, run on localhost' → code_project",
          is_code_creation_intent("Build me a traffic light animation in HTML/CSS and run on localhost, give me the link"))
    check("EN: 'create a react landing page' → code_project",
          is_code_creation_intent("Create a React landing page with dark mode"))
    check("EN: 'what is css?' → suhbat",
          not is_code_creation_intent("What is CSS?"))
    check("UZ_CYR: 'HTML да светофор ярат' → code_project",
          is_code_creation_intent("HTML да светофор анимациясини ярат ва localhost да ишга тушир"))

    # Regressiya: split_reasoning meta-analysis leak'ni ushlashi shart.
    # PM ba'zi modellar (masalan Nemotron) ichki tahlilni javob sifatida
    # chiqarib qo'yardi — foydalanuvchi shikoyati.
    leaked_en = 'The user wants me to act as PM.\nLet me analyze this task.\n\nSalom, bajaramiz.\n```json\n{"task_type":"code_project"}\n```'
    r_en, c_en = split_reasoning(leaked_en)
    check("EN: 'The user wants me to...' meta-leak reasoning'ga ajratiladi",
          "The user wants me" in r_en and "Salom" in c_en and "The user wants me" not in c_en,
          f"reasoning={r_en[:80]!r} clean={c_en[:80]!r}")
    leaked_ru = 'Пользователь хочет удалить проекты.\n\nЗдравствуйте, приступаю.\n```json\n{"task_type":"code_project"}\n```'
    r_ru, c_ru = split_reasoning(leaked_ru)
    check("RU: 'Пользователь хочет...' meta-leak reasoning'ga ajratiladi",
          "Пользователь хочет" in r_ru and "Здравствуйте" in c_ru and "Пользователь хочет" not in c_ru,
          f"reasoning={r_ru[:80]!r} clean={c_ru[:80]!r}")
    # Sof javob buzilmasin
    plain = 'Salom!\n```json\n{"task_type":"conversational"}\n```'
    r_p, c_p = split_reasoning(plain)
    check("Sof javob (meta-leak yo'q) tegilmaydi", not r_p and c_p == plain.strip())

    spec = extract_json_block('Reja...\n```json\n{"specialist_role": "ui_designer", "files": ["a.css"]}\n```')
    check("PM JSON rejasi ajratiladi", spec and spec["specialist_role"] == "ui_designer", str(spec))
    check("JSON bo'lmasa None qaytadi", extract_json_block("oddiy matn") is None)

    check("QA balli ajratiladi", extract_score("Yaxshi ish.\nBaho: 87/100") == 87.0)
    check("Score formati ham ajratiladi", extract_score("Score: 42") == 42.0)
    check("ball topilmasa default qaytadi", extract_score("ballsiz matn", default=None) is None)

    incomplete = {"task_type": "code_project", "files": ["index.html"], "subtasks": []}
    check("PM rejasidagi tekshirilmaydigan bo'shliqlar aniqlanadi",
          len(plan_quality_issues(incomplete)) >= 3, str(plan_quality_issues(incomplete)))
    complete = {
        "task_type": "code_project", "files": ["index.html"],
        "acceptance_criteria": ["Sahifa brauzerda ochiladi"],
        "verification_command": "node --check app.js",
        "subtasks": [
            {"title": "Tuzilma", "file": "index.html", "detail": "", "done_when": "element bor"},
            {"title": "Stil", "file": "index.html", "detail": "", "done_when": "klass bor"},
            {"title": "Tekshiruv", "file": "index.html", "detail": "", "done_when": "buyruq o'tadi"},
        ],
    }
    check("to'liq PM reja contractdan o'tadi", not plan_quality_issues(complete), str(plan_quality_issues(complete)))


def test_cache():
    print("\n=== 9. Prompt kesh ===")
    msgs = [{"role": "user", "content": "test-cache-key"}]
    prompt_cache.set("m1", msgs, {"text": "javob"}, tokens_saved=100)
    hit = prompt_cache.get("m1", msgs)
    check("kesh saqlaydi va qaytaradi", hit and hit["response"]["text"] == "javob")
    check("boshqa xabarda kesh tegmaydi", prompt_cache.get("m1", [{"role": "user", "content": "boshqa"}]) is None)

    stats = prompt_cache.get_stats()
    check("kesh statistikasi to'liq",
          {"total_cached_entries", "hit_rate_pct", "max_entries", "evictions"} <= set(stats))
    check("kesh o'lchami cheklangan", stats["total_cached_entries"] <= stats["max_entries"])


def test_usage_ledger():
    """
    Token hisob daftari: provayder / model / vazifa / agent kesimlari.

    Bu testlar tarmoqqa chiqmaydi — `record()` to'g'ridan-to'g'ri chaqiriladi,
    shuning uchun kvota sarflanmaydi.
    """
    print("\n=== 10. Token hisob daftari ===")
    from ant_colony.llm.usage_ledger import UsageLedger

    # MUHIM: test o'z vaqtinchalik papkasida ishlaydi — foydalanuvchining
    # haqiqiy token hisoboti (data/usage/) hech qachon o'chirilmaydi.
    tmp_dir = tempfile.mkdtemp(prefix="ant-usage-test-")
    ledger = UsageLedger(base_dir=Path(tmp_dir))

    async def scenario():
        with ledger.task_scope("t1", label="Sayt yasab ber", kind="orchestration"):
            with ledger.agent_scope("Project Manager", role="pm", phase="planning"):
                ledger.record(provider="gemini", model="gemini-3.7-flash",
                              prompt_tokens=1000, completion_tokens=200, duration_ms=800)

            async def worker(name, provider, model, ptok):
                with ledger.agent_scope(name, role="coder", phase="execution"):
                    await asyncio.sleep(0)
                    ledger.record(provider=provider, model=model,
                                  prompt_tokens=ptok, completion_tokens=100, duration_ms=1000)

            # Parallel agentlar — kontekst aralashib ketmasligi kerak.
            await asyncio.gather(
                worker("Senior Engineer", "gemini", "gemini-3.6-flash", 4000),
                worker("QA Specialist", "17_wtf", "posiden/deepseek-v4-flash", 2000),
            )
        ledger.finish_task("t1", status="completed", score=90.0)

        # Vazifadan TASHQARIDA qilingan chaqiruv hech qaysi vazifaga tegishli emas.
        ledger.record(provider="gemini", model="gemini-3.5-flash-lite",
                      prompt_tokens=50, completion_tokens=10)

    asyncio.run(scenario())

    summary = ledger.summary()
    totals = summary["totals"]
    check("umumiy token yig'indisi to'g'ri",
          totals["total_tokens"] == 1200 + 4100 + 2100 + 60, str(totals["total_tokens"]))
    check("chaqiruvlar soni to'g'ri", totals["calls"] == 4, str(totals["calls"]))

    providers = {p["provider"]: p for p in summary["by_provider"]}
    check("provayder kesimi mavjud", set(providers) == {"gemini", "17_wtf"}, str(set(providers)))
    check("provayder tokenlari to'g'ri",
          providers["gemini"]["total_tokens"] == 1200 + 4100 + 60
          and providers["17_wtf"]["total_tokens"] == 2100,
          f'gemini={providers["gemini"]["total_tokens"]} wtf={providers["17_wtf"]["total_tokens"]}')
    check("ulushlar 100% ga yaqin",
          abs(sum(p["share_pct"] for p in summary["by_provider"]) - 100.0) < 1.0)

    models = {m["model"]: m for m in summary["by_model"]}
    check("model kesimi provayder bilan birga",
          models["gemini-3.6-flash"]["provider"] == "gemini"
          and models["posiden/deepseek-v4-flash"]["provider"] == "17_wtf")
    check("model tokenlari to'g'ri", models["gemini-3.6-flash"]["total_tokens"] == 4100)

    detail = ledger.task_detail("t1")
    check("vazifa tokeni faqat o'z chaqiruvlaridan",
          detail["totals"]["total_tokens"] == 1200 + 4100 + 2100,
          str(detail["totals"]["total_tokens"]))
    check("vazifa statusi va bahosi saqlandi",
          detail["status"] == "completed" and detail["score"] == 90.0)

    agents = {a["agent"]: a for a in detail["by_agent"]}
    check("parallel agentlar aralashmadi",
          agents["Senior Engineer"]["total_tokens"] == 4100
          and agents["QA Specialist"]["total_tokens"] == 2100,
          str({k: v["total_tokens"] for k, v in agents.items()}))
    check("PM rejalashtirish tokeni alohida", agents["Project Manager"]["total_tokens"] == 1200)
    check("agent kesimida narx ko'rsatilmaydi", "cost_usd" not in agents["QA Specialist"])

    rows = ledger.task_list()
    check("vazifalar ro'yxatida faqat chaqiruvi bor vazifalar",
          [r["task_id"] for r in rows] == ["t1"], str([r["task_id"] for r in rows]))

    block = ledger.task_usage_block("t1")
    check("yakuniy hodisa uchun blok tayyor",
          block["totals"]["total_tokens"] == 7400 and len(block["by_model"]) == 3)

    csv_text = ledger.export_csv("t1")
    check("CSV eksporti sarlavha + 3 qator", len(csv_text.strip().splitlines()) == 4,
          str(len(csv_text.strip().splitlines())))

    # Narx: prays-list bo'lmasa raqam o'ylab topilmaydi.
    free_cost = ledger.estimate_cost("gemini-3.7-flash", "gemini", 1000, 1000)
    unknown_cost = ledger.estimate_cost("не-существует", "нет-такого", 1000, 1000)
    check("katalogdagi bepul model 0 deb hisoblanadi", free_cost == 0.0, str(free_cost))
    check("noma'lum model narxi taxmin qilinmaydi", unknown_cost is None, str(unknown_cost))

    ledger.reset()
    check("reset statistikani tozalaydi", ledger.summary()["totals"]["calls"] == 0)

    from ant_colony.llm import usage_ledger as ul_module
    check("test haqiqiy hisobot papkasiga tegmadi",
          ledger.base_dir != ul_module.USAGE_DIR, str(ledger.base_dir))
    shutil.rmtree(tmp_dir, ignore_errors=True)


def test_monitor_config():
    print("\n=== 11. Kvota tejash sozlamalari ===")
    check("fon monitoringi oralig'i uzoq (kvota tejaydi)",
          AGENT_CONFIG["health_monitor_interval_s"] >= 300,
          str(AGENT_CONFIG["health_monitor_interval_s"]))
    check("bir raundda hamma model urilmaydi",
          AGENT_CONFIG["health_monitor_batch"] < len(MODELS_CATALOG))
    check("tekshirilmagan model 'online' deb ko'rsatilmaydi",
          all(s["status"] != "online" or s["total_checks"] > 0 for s in models_hub.stats.values()))

    models_hub.mark_busy(60)
    check("orkestratsiya vaqtida monitoring to'xtaydi", models_hub.busy_until > 0)
    models_hub.clear_busy()
    check("orkestratsiyadan keyin monitoring tiklanadi", models_hub.busy_until == 0)


def test_run_history():
    print("\n=== 12. Local run tarixi (SQLite) ===")
    with tempfile.TemporaryDirectory() as tmp:
        history = RunHistory(Path(tmp) / "runs.sqlite3")
        history.start_run("run-1", "Portfolio sahifasi yaratish", "uz", 100.0)
        history.record_event("run-1", {
            "type": "pm_plan_ready",
            "plan_content": "3 qadamli reja",
            "assigned_role": "frontend_architect",
        })
        history.record_event("run-1", {
            "type": "qa_verified",
            "qa_score": 93,
            "feedback": "Tekshiruvdan o'tdi",
        })
        history.finish_run("run-1", "completed", 125.0, {
            "project_dir": "/tmp/portfolio",
            "final_score": 91,
            "created_files": ["index.html"],
        })

        rows = history.list_runs()
        check("run tarixi SQLite'ga yoziladi",
              len(rows) == 1 and rows[0]["status"] == "completed", str(rows))
        check("run tarixi davomiylikni qaytaradi",
              rows[0]["duration_s"] == 25.0, str(rows))
        detail = history.get_run("run-1")
        check("run rejasi va yakuniy natijasi o'qiladi",
              detail and detail["plan"]["assigned_role"] == "frontend_architect"
              and detail["final"]["final_score"] == 91, str(detail))
        check("run tafsiloti davomiylikni qaytaradi",
              detail and detail["duration_s"] == 25.0, str(detail))
        check("faqat foydali dalillar event sifatida saqlanadi",
              detail and [e["type"] for e in detail["events"]] == ["pm_plan_ready", "qa_verified"], str(detail))


# ---------------------------------------------------------------- ONLINE

async def run_online_checks():
    """
    Haqiqiy provayder chaqiruvlari bilan tekshiruv.

    Nomi ataylab `test_` bilan boshlanmaydi: pytest uni avtomatik yig'ib olmasin.
    Ilgari u `test_online` edi va har `pytest` chaqiruvida "async def not natively
    supported" bilan yiqilardi hamda kvota sarflardi.
    Ishga tushirish: `python tests/test_platform.py --online`
    """
    print("\n=== ONLINE: haqiqiy model chaqiruvlari ===")
    from ant_colony.llm.client import llm_client

    res = await llm_client.complete(
        "posiden/deepseek-v4-flash",
        [{"role": "user", "content": "Faqat `PONG` deb javob ber."}],
        temperature=0.0, max_tokens=20,
    )
    check("LLM chaqiruvi ishlaydi", res["success"], res.get("error", ""))
    if res["success"]:
        print(f"     model={res['model_used']} provider={res['provider']} "
              f"{res['duration_ms']}ms fallback={res['fallback_used']}")

    with tempfile.TemporaryDirectory() as tmp:
        set_active_project_dir(Path(tmp))
        res = await llm_client.complete(
            "posiden/deepseek-v4-flash",
            [{"role": "user", "content": "`hello.txt` nomli faylga `salom` yozing."}],
            tools=get_tool_schemas(["write_file"]),
            temperature=0.0, max_tokens=500,
        )
        check("native function-calling javob qaytaradi", res["success"], res.get("error", ""))
        if res["success"]:
            print(f"     tool_calls={[c['name'] for c in res['tool_calls']]}")

    print("\n--- Agentic loop (haqiqiy fayl yaratish) ---")
    from ant_colony.core.agent_loop import run_agent
    with tempfile.TemporaryDirectory() as tmp:
        set_active_project_dir(Path(tmp))
        final = None
        async for ev in run_agent(
            station="coder", agent_name="Test Coder",
            model_id=skill_matrix.get_best_model_for_role("backend_engineer", explore=False),
            role_md=skill_matrix.get_role_md_content("backend_engineer.md"),
            task="`squares.py` fayl yarating: 1 dan 10 gacha sonlar kvadratlari yig'indisini chop etsin. Keyin ishga tushirib tekshiring.",
            tool_names=["write_file", "read_file", "execute_python"],
            max_steps=5, temperature=0.1, max_tokens=2000,
        ):
            if ev["type"] == "station_action":
                print(f"     [{ev['action_type']}] {ev['tool']}"
                      + (f" ok={ev.get('success')}" if ev["action_type"] == "tool_result" else ""))
            elif ev["type"] == "agent_done":
                final = ev["result"]

        check("agent asbob chaqirdi", final and final.tool_calls > 0,
              f"tool_calls={final.tool_calls if final else 'None'}")
        check("agent haqiqiy fayl yozdi", final and final.produced_artifacts,
              f"files={final.files_written if final else 'None'}")
        if final:
            print(f"     qadam={final.steps} asbob={final.tool_calls} "
                  f"xato={final.tool_failures} fayl={final.files_written}")


def main():
    online = "--online" in sys.argv

    test_tools()
    test_tool_dispatch()
    test_tool_call_parsing()
    test_message_conversion()
    test_alibaba_model_studio_provider()
    test_fallback_chain()
    test_model_selection()
    test_scoring()
    test_orchestration_helpers()
    test_cache()
    test_usage_ledger()
    test_monitor_config()
    test_run_history()

    if online:
        asyncio.run(run_online_checks())
    else:
        print("\n(ONLINE testlar o'tkazib yuborildi — ishga tushirish: --online)")

    print("\n" + "=" * 60)
    print(f"O'TDI: {PASSED}   YIQILDI: {len(FAILED)}")
    if FAILED:
        print("\nYiqilgan testlar:")
        for f in FAILED:
            print(f"  - {f}")
        sys.exit(1)
    print("BARCHA TESTLAR MUVAFFAQIYATLI O'TDI")


if __name__ == "__main__":
    main()
