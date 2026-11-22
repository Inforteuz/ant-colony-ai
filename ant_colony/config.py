"""
Configuration and model definitions for Ant Colony AI Platform.
"""
import os
import json
from pathlib import Path
from typing import Dict, Any

# Paket `ant_colony/` ichida joylashgan, shuning uchun repo ildizi — ikki daraja tepada.
# Barcha yo'l konstantalari shu yerdan hosil bo'ladi.
PACKAGE_DIR = Path(__file__).resolve().parent
BASE_DIR = PACKAGE_DIR.parent


def _load_dotenv(path: Path) -> None:
    """
    `.env` faylini muhit o'zgaruvchilariga yuklaydi (tashqi kutubxonasiz).

    MUHIM: ilgari setup sehrgari `.env` faylini YOZARDI, lekin uni hech kim
    O'QIMASDI — serverni qayta ishga tushirgach kalitlar yo'qolardi va ilova
    faqat kodga yozib qo'yilgan zaxira kalitlar hisobiga ishlardi. Endi kalitlar
    haqiqatan ham `.env` dan tiklanadi.

    Tizim muhitida allaqachon mavjud qiymat ustunroq — CI/Docker'da `.env`
    faylni majburan bosib o'tmasligi uchun.
    """
    if not path.exists():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except Exception:
        # Buzuq `.env` butun ilovani to'xtatmasligi kerak.
        pass


_load_dotenv(BASE_DIR / ".env")

# Ishchi (vaqtinchalik) fayllar va runtime holati.
WORKSPACE_DIR = Path(os.getenv("ANT_WORKSPACE_DIR", str(BASE_DIR / "workspace"))).expanduser()
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

# Runtime holati bitta joyda: kesh, ELO matritsasi, PM xotirasi, loglar.
DATA_DIR = Path(os.getenv("ANT_DATA_DIR", str(BASE_DIR / "data"))).expanduser()
DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)

# Rol yo'riqnomalari (Markdown) va veb-interfeys.
ROLES_DIR = BASE_DIR / "roles"
STATIC_DIR = BASE_DIR / "static"

# --- Til (language) sozlamalari ---
# Plateforma qo'llab-quvvatlaydigan tillar. Kodlar: en / uz (Lotin) /
# uz_cyr (Kirill) / ru / auto. `auto` — foydalanuvchi kirish tilini aniqlaydi.
SUPPORTED_LANGUAGES = {
    "en": "English",
    "uz": "O'zbek (Lotin)",
    "uz_cyr": "O'zbek (Kirill)",
    "ru": "Русский",
    "auto": "Auto (kirish tilidan)",
}
# Standart til: `APP_LANGUAGE` env orqali o'zgartiriladi (.env da).
DEFAULT_LANGUAGE = os.getenv("APP_LANGUAGE", "auto")

# Ilova darajasidagi sozlamalar (tanlangan til va h.k.) — runtime'da saqlanadi.
APP_SETTINGS_PATH = DATA_DIR / "app_settings.json"


def load_app_settings() -> Dict[str, Any]:
    """Ilova sozlamalarini o'qiydi (mavjud bo'lsa)."""
    defaults: Dict[str, Any] = {"language": DEFAULT_LANGUAGE}
    try:
        if APP_SETTINGS_PATH.exists():
            data = json.loads(APP_SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
    except Exception:
        pass
    # Tanlangan til SUPPORTED_LANGUAGES ichida bo'lishi shart.
    if defaults.get("language") not in SUPPORTED_LANGUAGES:
        defaults["language"] = DEFAULT_LANGUAGE
    return defaults


def save_app_settings(data: Dict[str, Any]) -> None:
    """Ilova sozlamalarini yozadi (masalan, tanlangan til)."""
    try:
        APP_SETTINGS_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def get_language_preference() -> str:
    """Joriy til afzalligi (UI/agent uchun)."""
    return load_app_settings().get("language", DEFAULT_LANGUAGE)




# Loyihalar papkasi. Standart — foydalanuvchi uy katalogidagi `AntColonyProjects`.
# Har qanday OS'da ishlaydi; `PROJECTS_BASE_DIR` env orqali o'zgartiriladi.
# (Ilgari bu yerda `/Users/apple/Desktop/04_Loyihalar` qattiq yozilgan edi —
#  boshqa foydalanuvchida ham, Linux/Windows'da ham ishlamasdi.)
_projects_env = os.getenv("PROJECTS_BASE_DIR", "").strip()
PROJECTS_BASE_DIR = Path(_projects_env).expanduser() if _projects_env else (Path.home() / "AntColonyProjects")
try:
    PROJECTS_BASE_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    pass

# API kalitlari FAQAT muhit o'zgaruvchilaridan o'qiladi (`.env` fayli yoki tizim env).
# Kodda hech qanday kalit saqlanmaydi — `.env.example` dan nusxa oling:
#     cp .env.example .env
# va o'z kalitlaringizni qo'ying. Kamida bitta provayder kaliti kerak.
PROVIDERS = {
    "gemini": {
        "id": "gemini",
        "name": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "default_key": os.getenv("GEMINI_API_KEY", ""),
        "chat_endpoint": "/models",
        "supports_native_tools": True
    },
    "b_ai": {
        "id": "b_ai",
        "name": "b.ai services",
        "base_url": "https://api.b.ai/v1",
        "default_key": os.getenv("BAI_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    },
    "17_wtf": {
        "id": "17_wtf",
        "name": "17.wtf API",
        "base_url": "https://api.17.wtf/v1",
        "default_key": os.getenv("WTF_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "messages_endpoint": "/messages",
        "supports_native_tools": True
    },
    "openrouter": {
        "id": "openrouter",
        "name": "OpenRouter.ai",
        "base_url": "https://openrouter.ai/api/v1",
        "default_key": os.getenv("OPENROUTER_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    },
    "github": {
        # 2026-08-25: GitHub Models xizmati YOPILGAN. Endpoint
        # `models.inference.ai.azure.com` DNS'da yo'q, yangi
        # `models.github.ai` esa HTTP 410 `github_models_retirement_brownout`
        # qaytaradi. Provayder o'chirilmadi (kelajakda qaytsa oson yoqiladi),
        # lekin `retired: True` uni model tanlovidan chetlatadi.
        "retired": True,
        "retired_reason": "GitHub Models xizmati yopilgan (retirement brownout, 2026-08).",
        "id": "github",
        "name": "GitHub Models",
        "base_url": "https://models.inference.ai.azure.com",
        "default_key": os.getenv("GITHUB_TOKEN", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    },
    "groq": {
        "id": "groq",
        "name": "Groq Cloud (LPU Ultra-Fast)",
        "base_url": "https://api.groq.com/openai/v1",
        "default_key": os.getenv("GROQ_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    },
    "openai": {
        "id": "openai",
        "name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_key": os.getenv("OPENAI_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    },
    "alibaba_model_studio": {
        "id": "alibaba_model_studio",
        "name": "Alibaba Cloud Model Studio",
        "base_url": os.getenv("ALIBABA_MODEL_STUDIO_BASE_URL", ""),
        "default_key": os.getenv("ALIBABA_MODEL_STUDIO_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    },
    "alibaba_token_plan": {
        "id": "alibaba_token_plan",
        "name": "Alibaba Cloud Token Plan",
        "base_url": os.getenv(
            "ALIBABA_TOKEN_PLAN_BASE_URL",
            "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
        ),
        "default_key": os.getenv("ALIBABA_TOKEN_PLAN_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    },
    "custom": {
        "id": "custom",
        "name": "Custom Provider / Ollama",
        "base_url": os.getenv("CUSTOM_BASE_URL", ""),
        "default_key": os.getenv("CUSTOM_API_KEY", ""),
        "chat_endpoint": "/chat/completions",
        "supports_native_tools": True
    }
}

# --- Agent xatti-harakati sozlamalari ---
AGENT_CONFIG = {
    # Bitta agent ichida ketma-ket bajarishi mumkin bo'lgan tool qadamlar soni.
    # 2026-08-22 (8ada2d9) da coder/repair/QA/security agentlariga
    # browser+HTTP+background-shell asboblari qo'shildi (coder: 6->16 ta),
    # lekin bu qiymat 8'da qolib ketgan edi — model o'qish/tekshirish
    # asboblariga qadam sarflab, write_file'ga yetib bormay qolardi
    # (docs/HANDOFF.md T15). 14 — kengaygan asbob to'plamiga mos byudjet.
    "max_tool_steps": int(os.getenv("AGENT_MAX_TOOL_STEPS", "14")),
    # QA bahosi shu qiymatdan past bo'lsa, kod tuzatish (repair) sikli ishga tushadi.
    "repair_threshold": float(os.getenv("AGENT_REPAIR_THRESHOLD", "80")),
    # Maksimal tuzatish sikllari soni.
    "max_repair_rounds": int(os.getenv("AGENT_MAX_REPAIR_ROUNDS", "2")),
    # LLM chaqiruvi uchun bazaviy timeout (sekund) — max_tokens hisobiga oshiriladi.
    "llm_base_timeout_s": float(os.getenv("AGENT_LLM_BASE_TIMEOUT", "45")),
    "llm_max_timeout_s": float(os.getenv("AGENT_LLM_MAX_TIMEOUT", "210")),
    # Har bir model uchun qayta urinishlar (429/5xx holatlarida).
    "llm_retries_per_model": int(os.getenv("AGENT_LLM_RETRIES", "2")),
    # Model tanlashda o'rganish uchun tasodifiy izlanish ulushi (epsilon-greedy).
    "exploration_rate": float(os.getenv("AGENT_EXPLORATION_RATE", "0.15")),
    # Fon monitoringi oralig'i (sekund). Bepul kvotani tejash uchun uzoq oraliq.
    "health_monitor_interval_s": int(os.getenv("AGENT_HEALTH_INTERVAL", "600")),
    # Bir raundda tekshiriladigan model soni (aylanma navbat bilan).
    "health_monitor_batch": int(os.getenv("AGENT_HEALTH_BATCH", "4")),
    # LLM generation defaults — Setup wizard'dan o'zgartirilishi mumkin.
    "default_temperature": float(os.getenv("AGENT_DEFAULT_TEMPERATURE", "0.2")),
    "default_max_tokens": int(os.getenv("AGENT_DEFAULT_MAX_TOKENS", "8192")),
    # Tool-agent tarixining promptga yuboriladigan maksimal hajmi. Eski tool
    # natijalari qisqartiriladi, lekin oxirgi qadamlar to'liq qoladi.
    "context_max_chars": int(os.getenv("AGENT_CONTEXT_MAX_CHARS", "26000")),
    # Vision (rasm/video) qo'llab-quvvatlash — global feature flag.
    "enable_vision": os.getenv("AGENT_ENABLE_VISION", "true").lower() in ("true", "1", "yes"),
    # Faqat bepul modellar bilan ishlash rejimi (paid modellar chetlanadi).
    # `.env` va `.env.example` da nom AGENT_FREE_MODELS_ONLY. Ilgari bu yerda
    # faqat AGENT_FREE_ONLY o'qilardi — ya'ni `.env` dagi sozlama HECH QACHON
    # ishlamagan. Ikkalasini ham qabul qilamiz (yangi nom ustun).
    "free_models_only": (
        os.getenv("AGENT_FREE_MODELS_ONLY")
        or os.getenv("AGENT_FREE_ONLY", "false")
    ).lower() in ("true", "1", "yes"),
}

MODELS_CATALOG = [
    # Google Gemini Models (1M Context)
    {
        "id": "gemini-3.7-flash",
        "provider": "gemini",
        "name": "Gemini 3.7 Flash (1M Context)",
        "context_window": 1048576,
        "max_output": 65536,
        "features": ["1M Context", "Fast Reasoning", "Multimodal", "Code"],
        "supports_reasoning": True,
        "recommended_for": "pm",
        "default_role": "Master Project Manager & Chief Architect",
        "is_free": True
    },
    {
        "id": "gemini-3.6-flash",
        "provider": "gemini",
        "name": "Gemini 3.6 Flash (1M Context)",
        "context_window": 1048576,
        "max_output": 65536,
        "features": ["1M Context", "High Speed", "General"],
        "supports_reasoning": True,
        "recommended_for": "coding",
        "default_role": "Senior Logic Engineer",
        "is_free": True
    },
    {
        "id": "gemini-3.5-flash-lite",
        "provider": "gemini",
        "name": "Gemini 3.5 Flash Lite",
        "context_window": 1048576,
        "max_output": 65536,
        "features": ["1M Context", "Ultra Fast", "Lightweight"],
        "supports_reasoning": False,
        "recommended_for": "fast_tasks",
        "default_role": "Rapid Scripting & QA Tester",
        "is_free": True
    },
    # 2026-08-26: "gemini-2.5-flash" olib tashlandi. Google API to'g'ridan-to'g'ri
    # 404 bilan javob beradi: "This model models/gemini-2.5-flash is no longer
    # available to new users. Please update your code to use
    # models/gemini-3.6-flash" — bu model allaqachon katalogda bor, shuning
    # uchun shunchaki dublikat/o'lik yozuvni o'chirib tashladik.
    # --- b.ai services (OpenAI-mos, https://api.b.ai/v1) ---
    # 2026-08-25 da 42 ta modelning HAMMASI sinaldi. Uch xil javob bor:
    #   200                                   -> bepul tarifda ishlaydi
    #   403 "Deposit required to unlock..."   -> premium, depozit talab qiladi
    #   400 "credit insufficient balance=0"   -> kredit asosida, balans nol
    # Loyihaning maqsadi bepul modellar bilan ishlash, shuning uchun katalogda
    # FAQAT 200 qaytargan 4 ta model turadi. Pullik modellar ataylab
    # qo'shilmagan: ular zaxira zanjirini to'ldirib, har chaqiruvda 403/400
    # bilan qaytardi. Depozit qo'yilsa — shu izohga qarab qo'shish mumkin.
    #
    # DIQQAT: b.ai da qattiq rate-limit bor (parallel so'rovlarda 429).
    # Diagnostikani ketma-ket, pauza bilan yugurtiring.
    {
        "id": "hy3",
        "provider": "b_ai",
        "name": "Hy3 (b.ai)",
        "context_window": 262144,
        "max_output": 65536,
        "features": ["Tools", "Reasoning", "Coding", "Free"],
        "supports_reasoning": True,
        "recommended_for": "coding",
        "default_role": "Code Architect & Full-Stack Developer",
        "is_free": True
    },
    {
        "id": "deepseek-v4-flash",
        "provider": "b_ai",
        "name": "DeepSeek V4 Flash (b.ai)",
        "context_window": 262144,
        "max_output": 65536,
        "features": ["Tools", "Functions", "Reasoning", "Coding", "Free"],
        "supports_reasoning": True,
        "recommended_for": "coding",
        "default_role": "Code Architect & Full-Stack Developer",
        "is_free": True
    },
    {
        "id": "deepseek-v4-flash-vision-exp",
        "provider": "b_ai",
        "name": "DeepSeek V4 Flash Vision (b.ai)",
        "context_window": 262144,
        "max_output": 65536,
        "features": ["Tools", "Vision", "Reasoning", "Free"],
        "supports_reasoning": True,
        "recommended_for": "general",
        "default_role": "Full-Stack Generalist",
        "is_free": True
    },
    {
        "id": "mimo-v2.5",
        "provider": "b_ai",
        "name": "MiMo v2.5 (b.ai)",
        "context_window": 131072,
        "max_output": 32768,
        "features": ["Tools", "General", "Free"],
        "supports_reasoning": False,
        "recommended_for": "general",
        "default_role": "Full-Stack Generalist",
        "is_free": True
    },
    # 17.wtf Models
    {
        "id": "posiden/ox-alpha",
        "provider": "17_wtf",
        "name": "Ox Alpha (17.wtf)",
        "context_window": 131072,
        "max_output": 32768,
        "features": ["Tools", "Reasoning", "Free"],
        "supports_reasoning": True,
        "recommended_for": "general",
        "default_role": "Full-Stack Generalist",
        "is_free": True
    },
    {
        "id": "posiden/nemotron-3.5-lightning",
        "provider": "17_wtf",
        "name": "Nemotron 3.5 Lightning",
        "context_window": 262144,
        "max_output": 131072,
        "features": ["Ultra Fast", "Tools", "Functions", "Reasoning"],
        "supports_reasoning": True,
        "recommended_for": "fast_tasks",
        "default_role": "Rapid Scripting & Bug Triager",
        "is_free": True
    },
    {
        "id": "posiden/hy3",
        "provider": "17_wtf",
        "name": "HY3 Enterprise",
        "context_window": 268288,
        "max_output": 262144,
        "features": ["Tools", "Functions", "Reasoning"],
        "supports_reasoning": True,
        "recommended_for": "general",
        "default_role": "General Intelligence Coordinator",
        "is_free": True
    },
    {
        "id": "posiden/nemotron-3-ultra",
        "provider": "17_wtf",
        "name": "Nemotron 3 Ultra (1M Context)",
        "context_window": 1048576,
        "max_output": 1048576,
        "features": ["1M Context", "Deep Reasoning", "Tools"],
        "supports_reasoning": True,
        "recommended_for": "large_context",
        "default_role": "Complex System Architect",
        "is_free": True
    },
    {
        "id": "elon/grok-4.5-free",
        "provider": "17_wtf",
        "name": "Grok 4.5 Free (17.wtf)",
        "context_window": 131072,
        "max_output": 16384,
        "features": ["Free", "Tools", "Fast"],
        "supports_reasoning": True,
        "recommended_for": "general",
        "default_role": "General Assistant",
        "is_free": True
    },
    # OpenRouter Models
    {
        "id": "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
        "provider": "openrouter",
        "name": "Nemotron 3 Nano Omni Reasoning",
        "context_window": 131072,
        "max_output": 32768,
        "features": ["Reasoning Tokens", "Tools", "Fast"],
        "supports_reasoning": True,
        "recommended_for": "reasoning",
        "default_role": "Math & Logic Solver",
        "is_free": True
    },
    {
        "id": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "provider": "openrouter",
        "name": "Nemotron 3 Ultra 550B",
        "context_window": 262144,
        "max_output": 65536,
        "features": ["Massive 550B", "Reasoning", "Tools"],
        "supports_reasoning": True,
        "recommended_for": "complex_planning",
        "default_role": "Project Lead & Master Planner",
        "is_free": True
    },
    {
        "id": "cohere/north-mini-code:free",
        "provider": "openrouter",
        "name": "Cohere North Mini Code",
        "context_window": 131072,
        "max_output": 16384,
        "features": ["Specialized Code", "Python/JS", "Tools"],
        "supports_reasoning": False,
        "recommended_for": "coding",
        "default_role": "Code Reviewer & Quality Auditor",
        "is_free": True
    },
    {
        "id": "poolside/laguna-xs-2.1:free",
        "provider": "openrouter",
        "name": "Poolside Laguna XS 2.1",
        "context_window": 65536,
        "max_output": 8192,
        "features": ["Ultra Fast TTFT", "Assistant"],
        "supports_reasoning": False,
        "recommended_for": "fast_tasks",
        "default_role": "Instant Responder & Note Taker",
        "is_free": True
    },
    {
        "id": "dots-studio/dots-3-note-preview:free",
        "provider": "openrouter",
        "name": "Dots 3 Note Preview",
        "context_window": 65536,
        "max_output": 16384,
        "features": ["Note Generation", "Summarization", "Fast"],
        "supports_reasoning": False,
        "recommended_for": "fast_tasks",
        "default_role": "Fast Note Taker & Summarizer",
        "is_free": True
    },
    {
        "id": "liquid/lfm-2.5-2.6b:free",
        "provider": "openrouter",
        "name": "Liquid LFM 2.5 2.6B",
        "context_window": 32768,
        "max_output": 8192,
        "features": ["Liquid State Machine", "Ultra Fast"],
        "supports_reasoning": False,
        "recommended_for": "fast_tasks",
        "default_role": "Micro-Agent & Rapid Triager",
        "is_free": True
    },
    # Alibaba Cloud Token Plan (OpenAI-compatible, interactive agent use).
    # Media modellari alohida pipeline talab qiladi; agent orkestratori uchun
    # faqat Chat Completions orqali ishlaydigan text/reasoning modellar kiritilgan.
    {
        "id": "qwen3.8-max", "provider": "alibaba_token_plan",
        "name": "Qwen 3.8 Max (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Reasoning", "Coding", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "complex_planning", "default_role": "Project Lead & Master Planner", "is_free": False
    },
    {
        "id": "qwen3.7-plus", "provider": "alibaba_token_plan",
        "name": "Qwen 3.7 Plus (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Reasoning", "Coding", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "coding", "default_role": "Code Architect & Full-Stack Developer", "is_free": False
    },
    {
        "id": "qwen3.7-max", "provider": "alibaba_token_plan",
        "name": "Qwen 3.7 Max (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Reasoning", "Coding", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "reasoning", "default_role": "Complex System Architect", "is_free": False
    },
    {
        "id": "qwen3.6-flash", "provider": "alibaba_token_plan",
        "name": "Qwen 3.6 Flash (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Fast", "Reasoning", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "fast_tasks", "default_role": "Rapid Scripting & QA Tester", "is_free": False
    },
    {
        "id": "deepseek-v4-pro-0813", "provider": "alibaba_token_plan",
        "name": "DeepSeek V4 Pro 0813 (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Reasoning", "Coding", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "coding", "default_role": "Senior Full-Stack Developer", "is_free": False
    },
    {
        "id": "deepseek-v4-pro", "provider": "alibaba_token_plan",
        "name": "DeepSeek V4 Pro (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Reasoning", "Coding", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "coding", "default_role": "Senior Full-Stack Developer", "is_free": False
    },
    {
        "id": "deepseek-v4-flash-0731", "provider": "alibaba_token_plan",
        "name": "DeepSeek V4 Flash 0731 (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Fast", "Reasoning", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "fast_tasks", "default_role": "Rapid Scripting & Bug Triager", "is_free": False
    },
    {
        "id": "glm-5.2", "provider": "alibaba_token_plan",
        "name": "GLM 5.2 (Alibaba Token Plan)", "context_window": 128000, "max_output": 8192,
        "features": ["Reasoning", "General", "Alibaba Token Plan"], "supports_reasoning": True,
        "recommended_for": "general", "default_role": "Full-Stack Generalist", "is_free": False
    },
    # 2026-08-26: "liquid/lfm-2.5-embedding-350m:free" olib tashlandi. Bu —
    # EMBEDDING modeli (matnni vektorga aylantiradi), chat/completion so'rovini
    # UMUMAN qabul qilmaydi — har chaqiruvda OpenRouter shu xatoni qaytaradi:
    # "is an embedding model and cannot be used with the chat/completions API".
    # Ya'ni bu yozuv ELO/rol tanlovida ko'rinsa ham, 100% muvaffaqiyatsizlikka
    # mahkum edi. Loyihada hozircha alohida embedding-model integratsiyasi yo'q,
    # shuning uchun umuman olib tashlandi (agar kerak bo'lsa — kelajakda
    # alohida "embeddings" rol/oqim sifatida qo'shiladi, umumiy chat katalogiga
    # emas).
    # GitHub Models (Free with GitHub Personal Access Token)
    {
        "id": "gpt-4o",
        "provider": "github",
        "name": "GPT-4o (GitHub Models)",
        "context_window": 128000,
        "max_output": 4096,
        "features": ["OpenAI Flagship", "Vision", "Code", "GitHub Token"],
        "supports_reasoning": True,
        "recommended_for": "coder",
        "default_role": "Full-Stack Engineer & Architect",
        "is_free": True
    },
    {
        "id": "DeepSeek-R1",
        "provider": "github",
        "name": "DeepSeek R1 (GitHub Models)",
        "context_window": 64000,
        "max_output": 8192,
        "features": ["Deep Reasoning", "Math & Logic", "GitHub Token"],
        "supports_reasoning": True,
        "recommended_for": "pm",
        "default_role": "Master Project Manager",
        "is_free": True
    },
    {
        "id": "Meta-Llama-3.3-70B-Instruct",
        "provider": "github",
        "name": "Llama 3.3 70B (GitHub Models)",
        "context_window": 128000,
        "max_output": 4096,
        "features": ["Open Weights", "High Intelligence", "GitHub Token"],
        "supports_reasoning": False,
        "recommended_for": "coder",
        "default_role": "Senior Software Engineer",
        "is_free": True
    },
    {
        "id": "Codestral-2501",
        "provider": "github",
        "name": "Codestral 2501 (GitHub Models)",
        "context_window": 256000,
        "max_output": 8192,
        "features": ["Code Generation", "256K Context", "GitHub Token"],
        "supports_reasoning": False,
        "recommended_for": "coder",
        "default_role": "Code Generation Specialist",
        "is_free": True
    },
    # Groq Cloud Ultra-Fast Models (LPU Speed)
    {
        "id": "groq/compound",
        "provider": "groq",
        "name": "Groq Compound (Ultra-Fast 500+ T/s)",
        "context_window": 128000,
        "max_output": 8192,
        "features": ["Groq LPU Speed", "Multi-Agent Routing", "Low Latency"],
        "supports_reasoning": False,
        "recommended_for": "pm",
        "default_role": "Rapid Project Manager & Coder",
        "is_free": True
    },
    {
        "id": "qwen/qwen3.6-27b",
        "provider": "groq",
        "name": "Qwen 3.6 27B (Groq LPU)",
        "context_window": 32768,
        "max_output": 8192,
        "features": ["Deep Reasoning", "Code & Math", "Groq Speed"],
        "supports_reasoning": True,
        "recommended_for": "coder",
        "default_role": "Full-Stack Algorithm Engineer",
        "is_free": True
    },
    {
        "id": "openai/gpt-oss-120b",
        "provider": "groq",
        "name": "GPT-OSS 120B (Groq LPU)",
        "context_window": 128000,
        "max_output": 8192,
        "features": ["120B Parameter Architecture", "High Intelligence", "Groq Speed"],
        "supports_reasoning": False,
        "recommended_for": "coder",
        "default_role": "Senior System Architect",
        "is_free": True
    },
    # OpenAI Models (paid — OPENAI_API_KEY required, not free-mode eligible)
    {
        "id": "gpt-4o",
        "provider": "openai",
        "name": "GPT-4o",
        "context_window": 128000,
        "max_output": 16384,
        "features": ["Vision", "Code", "Function Calling", "Multimodal"],
        "supports_reasoning": False,
        "recommended_for": "coder",
        "default_role": "Full-Stack Engineer & Architect",
        "is_free": False
    },
    {
        "id": "gpt-4o-mini",
        "provider": "openai",
        "name": "GPT-4o Mini",
        "context_window": 128000,
        "max_output": 16384,
        "features": ["Fast", "Vision", "Code", "Cost-Effective"],
        "supports_reasoning": False,
        "recommended_for": "fast_tasks",
        "default_role": "Rapid Responder & Note Taker",
        "is_free": False
    },
    {
        "id": "gpt-4.1",
        "provider": "openai",
        "name": "GPT-4.1",
        "context_window": 1047576,
        "max_output": 32768,
        "features": ["1M Context", "High Intelligence", "Vision", "Code"],
        "supports_reasoning": False,
        "recommended_for": "pm",
        "default_role": "Master Project Manager & Chief Architect",
        "is_free": False
    },
    {
        "id": "gpt-4.1-mini",
        "provider": "openai",
        "name": "GPT-4.1 Mini",
        "context_window": 1047576,
        "max_output": 32768,
        "features": ["1M Context", "Balanced", "Vision"],
        "supports_reasoning": False,
        "recommended_for": "coding",
        "default_role": "Code Architect & Full-Stack Developer",
        "is_free": False
    },
    {
        "id": "gpt-4.1-nano",
        "provider": "openai",
        "name": "GPT-4.1 Nano",
        "context_window": 1047576,
        "max_output": 32768,
        "features": ["1M Context", "Ultra Fast", "Lightweight"],
        "supports_reasoning": False,
        "recommended_for": "fast_tasks",
        "default_role": "Rapid Scripting & QA Tester",
        "is_free": False
    },
    {
        "id": "o3-mini",
        "provider": "openai",
        "name": "o3-mini",
        "context_window": 200000,
        "max_output": 100000,
        "features": ["Reasoning", "Math & Logic", "Code"],
        "supports_reasoning": True,
        "recommended_for": "reasoning",
        "default_role": "Math & Logic Solver",
        "is_free": False
    },
    {
        "id": "o1",
        "provider": "openai",
        "name": "o1",
        "context_window": 200000,
        "max_output": 100000,
        "features": ["Deep Reasoning", "Complex Planning"],
        "supports_reasoning": True,
        "recommended_for": "complex_planning",
        "default_role": "Project Lead & Master Planner",
        "is_free": False
    }
]

# Workstation definitions matching 3D Hive UI
WORKSTATIONS = {
    "pm": {
        "id": "pm",
        "name": "Центральное управление (PM HQ)",
        "role": "Project Manager & Master Architect",
        "color": "#8b5cf6",
        "default_model": "gemini-3.7-flash"
    },
    "coder": {
        "id": "coder",
        "name": "Инженер-разработчик",
        "role": "Senior Full-Stack & Algorithm Developer",
        "color": "#6366f1",
        "default_model": "posiden/deepseek-v4-flash"
    },
    "tester": {
        "id": "tester",
        "name": "Инженер тестирования (QA)",
        "role": "QA Engineer & Test Suite Runner",
        "color": "#06b6d4",
        "default_model": "posiden/nemotron-3.5-lightning"
    },
    "researcher": {
        "id": "researcher",
        "name": "Аналитик данных",
        "role": "Data Analyst & Web Researcher",
        "color": "#10b981",
        "default_model": "gemini-3.5-flash-lite"
    },
    "designer": {
        "id": "designer",
        "name": "Дизайнер UI/UX",
        "role": "Frontend Architect & UI/UX Specialist",
        "color": "#ec4899",
        "default_model": "posiden/deepseek-v4-flash"
    },
    "deployer": {
        "id": "deployer",
        "name": "Инженер DevOps",
        "role": "DevOps & Workspace Artifacts Packager",
        "color": "#f97316",
        "default_model": "cohere/north-mini-code:free"
    },
    "monitor": {
        "id": "monitor",
        "name": "Аудит безопасности",
        "role": "System Health & Performance Watcher",
        "color": "#f59e0b",
        "default_model": "poolside/laguna-xs-2.1:free"
    }
}
