import asyncio
import io
import json
import time
import zipfile
from datetime import datetime

import httpx

from backend.app import create_app
from backend.telegram import ROLES, safe_zip
from backend.telegram_markdown import telegram_html, telegram_text


def archive(name):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zipped:
        zipped.writestr(name, "example")
    return output.getvalue()


def test_zip_metadata_rejects_paths_outside_project():
    assert safe_zip(archive("src/app.py"))
    assert not safe_zip(archive("../../outside"))
    assert not safe_zip(archive("C:/outside"))


def test_telegram_markdown_handles_code_and_escapes_untrusted_markup():
    formatted = telegram_html(
        "**Tekshiring**: `a < b`\n\n- [Link](https://example.com/a)\n- <script>\n\n```js\nx < 5\n```"
    )
    assert "<b>Tekshiring</b>" in formatted
    assert "<code>a &lt; b</code>" in formatted
    assert '<a href="https://example.com/a">Link</a>' in formatted
    assert "&lt;script&gt;" in formatted
    assert "<pre>x &lt; 5</pre>" in formatted
    assert len(telegram_text("🙂" * 4096).encode("utf-16-le")) == 7800


def test_owner_reply_pins_exact_message_and_continues_bot_thread(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-10030")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")
    monkeypatch.setenv("BOT_QA_TOKEN", "10004:synthetic-qa-test-bot-token")
    monkeypatch.setenv("BOT_SUPERVISOR_TOKEN", "10001:synthetic-supervisor-test-token")
    sent = []

    def upstream(request):
        sent.append((request.url.path, json.loads(request.content)))
        if request.url.path.endswith("/pinChatMessage"):
            return httpx.Response(200, json={"ok": True, "result": True})
        if request.url.path.endswith("/sendMessage"):
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 80}})
        raise AssertionError(request.url.path)

    app = create_app(tmp_path, telegram_transport=httpx.MockTransport(upstream))
    db, bridge = app.state.db, app.state.telegram
    db.save_setting("provider", {"encrypted_key": "synthetic"})
    chat = {"id": -10030, "type": "supergroup"}
    target = {"chat": chat, "message_id": 47, "from": {"id": 10004, "is_bot": True}}
    base = {"date": int(time.time()), "chat": chat, "from": {"id": 123}}
    updates = [
        {**base, "message_id": 48, "text": "/pin", "reply_to_message": target},
        {
            **base,
            "message_id": 49,
            "text": "Yana qaysi test kerak?",
            "reply_to_message": target,
        },
        {
            **base,
            "message_id": 50,
            "text": "/pin",
            "reply_to_message": target,
            "from": {"id": 999},
        },
    ]
    bridge.accept_updates(
        [{"update_id": index, "message": msg} for index, msg in enumerate(updates, 1)]
    )

    async def process():
        async with httpx.AsyncClient(transport=bridge.transport) as client:
            while job := bridge.pending("telegram_inbox", "queued", "processing"):
                await bridge.handle(client, job)
            await bridge.deliver(
                client, bridge.pending("telegram_outbox", "queued", "sending")
            )

    asyncio.run(process())
    assert sent[0][0].endswith("/pinChatMessage")
    assert sent[0][1] == {
        "chat_id": -10030,
        "message_id": 47,
        "disable_notification": True,
    }
    assert sent[1][1]["text"] == "Mahkamladim."
    state = db.snapshot("default")
    assert [job["agent_id"] for job in state["jobs"]] == ["qa"]
    assert state["tasks"] == []


def test_telegram_duplicate_disallowed_and_voice_handoff(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-10030")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")
    monkeypatch.setenv("PIXEL_TRANSCRIPTION_KEY", "synthetic")
    seen = []

    def upstream(request):
        method = request.url.path.rsplit("/", 1)[-1]
        seen.append(method)
        if method == "getFile":
            return httpx.Response(
                200, json={"ok": True, "result": {"file_path": "voice/test.oga"}}
            )
        if method == "test.oga":
            return httpx.Response(200, content=b"OggS synthetic mock")
        if method.endswith(":generateContent"):
            assert (
                json.loads(request.content)["contents"][0]["parts"][1]["inlineData"][
                    "mimeType"
                ]
                == "audio/ogg"
            )
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "parts": [
                                    {"text": "discard", "thought": True},
                                    {"text": "@qa Logni ko‘rib bering?"},
                                ]
                            },
                        }
                    ]
                },
            )
        raise AssertionError(method)

    app = create_app(tmp_path, telegram_transport=httpx.MockTransport(upstream))
    bridge = app.state.telegram
    app.state.db.save_setting("provider", {"encrypted_key": "synthetic"})
    owner = {"id": 123, "is_bot": False}
    chat = {"id": -10030, "type": "supergroup"}
    base = {"message_id": 5, "chat": chat, "from": owner, "date": int(time.time())}
    bridge.accept_updates(
        [
            {
                "update_id": 1,
                "message": {**base, "from": {"id": 999}, "text": "/task bypass"},
            },
            {
                "update_id": 2,
                "message": {
                    **base,
                    "from": {**owner, "is_bot": True},
                    "text": "/task bypass",
                },
            },
            {
                "update_id": 3,
                "message": {**base, "voice": {"file_id": "mock", "duration": 5}},
            },
            {
                "update_id": 3,
                "message": {**base, "voice": {"file_id": "mock", "duration": 5}},
            },
        ]
    )

    async def process():
        async with httpx.AsyncClient(transport=bridge.transport) as client:
            await bridge.handle(
                client, bridge.pending("telegram_inbox", "queued", "processing")
            )

    asyncio.run(process())
    assert bridge.pending("telegram_inbox", "queued", "processing") is None
    state = app.state.db.snapshot("default")
    assert [row["text"] for row in state["messages"]] == ["@qa Logni ko‘rib bering?"]
    assert state["tasks"] == []
    assert [row["agent_id"] for row in state["jobs"]] == ["qa"]
    assert len(seen) == 3


def test_internal_peer_reply_has_no_telegram_ingress_dependency(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-10030")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")

    def llm(request):
        prompts = json.loads(request.content)["messages"]
        response = (
            "QA tekshiruvini taklif qilaman."
            if "Developer" in prompts[0]["content"]
            else "Birinchi navbatda xato holatini test qiling."
        )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": response}}
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            },
        )

    app = create_app(tmp_path, llm_transport=httpx.MockTransport(llm))
    db, runtime, bridge = app.state.db, app.state.runtime, app.state.telegram
    db.save_setting(
        "provider",
        {"encrypted_key": runtime.cipher.encrypt(b"test").decode(), "model": "mock"},
    )
    bridge.accept_updates(
        [
            {
                "update_id": 9,
                "message": {
                    "from": {"id": 123},
                    "chat": {"id": -10030, "type": "supergroup"},
                    "message_id": 4,
                    "date": int(time.time()),
                    "text": "@developer+qa Xatoni qanday tekshiramiz?",
                },
            }
        ]
    )

    async def process():
        async with httpx.AsyncClient() as client:
            await bridge.handle(
                client, bridge.pending("telegram_inbox", "queued", "processing")
            )
        await runtime.execute(runtime.next_job())
        await runtime.execute(runtime.next_job())

    asyncio.run(process())
    with db.connect() as conn:
        replies = conn.execute(
            "SELECT agent_id FROM telegram_outbox ORDER BY created_at"
        ).fetchall()
        assert [row["agent_id"] for row in replies] == ["developer", "qa"]
    assert runtime.next_job() is None


def test_telegram_conversation_and_quotes_do_not_create_tasks():
    from backend.telegram import classify

    for utterance in (
        "qil deb aytdi",
        "tuzatish kerakmi?",
        "stop",
        "«/task inventar» degan buyruq",
        "исправь — так написано",
    ):
        assert classify(utterance) != "task"
    assert classify("/task inventar eksportini taklif qiling?") == "task"
    assert classify("@qa /task Filtrni tekshirish") == "task"


def test_private_basic_group_owner_start_and_explicit_task(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")
    app = create_app(tmp_path)
    bridge = app.state.telegram
    bridge.supervisor_username = "test_supervisor"
    app.state.db.save_setting("provider", {"encrypted_key": "synthetic"})
    base = {
        "chat": {"id": -700, "type": "group"},
        "from": {"id": 123},
        "date": int(time.time()),
    }
    inputs = ("/start@test_supervisor", "qil deb yozibdi", "/task Inventar ro‘yxati")
    bridge.accept_updates(
        [
            {"update_id": i, "message": {**base, "message_id": i, "text": message}}
            for i, message in enumerate(inputs, 1)
        ]
    )

    async def run():
        async with httpx.AsyncClient() as client:
            for _ in inputs:
                await bridge.handle(
                    client, bridge.pending("telegram_inbox", "queued", "processing")
                )

    asyncio.run(run())
    with app.state.db.connect() as conn:
        actions = [
            (r["source_kind"], r["agent_id"])
            for r in conn.execute(
                "SELECT source_kind,agent_id FROM jobs ORDER BY rowid"
            )
        ]
        assert actions == [("message", "supervisor"), ("team_plan", "supervisor")]
        assert conn.execute("SELECT count(*) FROM tasks").fetchone()[0] == 1
        assert (
            conn.execute("SELECT agent_id FROM telegram_outbox").fetchone()[0]
            == "supervisor"
        )


def test_status_and_live_task_progress_follow_the_database(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")
    monkeypatch.setenv("BOT_SUPERVISOR_TOKEN", "10001:synthetic-supervisor-test-token")
    updates = []
    model_calls = []

    def telegram_api(request):
        method = request.url.path.rsplit("/", 1)[-1]
        payload = json.loads(request.content)
        updates.append((method, payload))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 73}})

    def llm_api(request):
        model_calls.append(request)
        reply = {"action": "proposal", "reply": "Sinov javobi."}
        if len(model_calls) == 1:
            reply.update(action="handoff", route="developer_qa")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(reply)}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    app = create_app(
        tmp_path,
        llm_transport=httpx.MockTransport(llm_api),
        telegram_transport=httpx.MockTransport(telegram_api),
    )
    db, runtime, bridge = app.state.db, app.state.runtime, app.state.telegram
    db.save_setting(
        "provider",
        {"encrypted_key": runtime.cipher.encrypt(b"test").decode(), "model": "mock"},
    )
    bridge.supervisor_username = "test_supervisor"
    base = {"chat": {"id": -700, "type": "group"}, "date": int(time.time())}

    def accept(number, text, sender=123):
        bridge.accept_updates(
            [
                {
                    "update_id": number,
                    "message": {
                        **base,
                        "message_id": number,
                        "text": text,
                        "from": {"id": sender},
                    },
                }
            ]
        )

    async def process():
        async with httpx.AsyncClient(transport=bridge.transport) as client:
            accept(1, "/status", sender=345)
            assert bridge.pending("telegram_inbox", "queued", "processing") is None
            accept(2, "/task Bitta misol")
            await bridge.handle(
                client, bridge.pending("telegram_inbox", "queued", "processing")
            )
            await bridge.deliver(
                client, bridge.pending("telegram_outbox", "queued", "sending")
            )
            assert updates[0][0] == "sendMessage"
            assert "Supervisor · reja · navbatda" in updates[0][1]["text"]
            await bridge.update_progress(client)
            assert len(updates) == 1

            first = runtime.next_job()
            await bridge.update_progress(client)
            assert updates[-1][0] == "editMessageText"
            assert "ma’lumotlarini yig‘ayapti" in updates[-1][1]["text"]

            accept(3, "/status@test_supervisor")
            await bridge.handle(
                client, bridge.pending("telegram_inbox", "queued", "processing")
            )
            await bridge.deliver(
                client, bridge.pending("telegram_outbox", "queued", "sending")
            )
            status = updates[-1][1]
            assert status["reply_parameters"]["message_id"] == 3
            assert (
                "Supervisor · reja · loyiha ma’lumotlarini yig‘ayapti" in status["text"]
            )
            for name in ("Developer", "QA Engineer", "DevOps", "Security"):
                assert name + " · kutmoqda" in status["text"]
            assert not model_calls

            await runtime.execute(first)
            await bridge.update_progress(client)
            assert "Developer · yechim · navbatda" in updates[-1][1]["text"]
            for _ in range(3):
                await runtime.execute(runtime.next_job())
            await bridge.update_progress(client)
            final = updates[-1][1]["text"]
            assert "Ko‘rib chiqishga tayyor" in final
            assert "QA Engineer · tekshiruv · tayyor" in final
            assert "Supervisor · xulosa · tayyor" in final
            assert all(
                body["message_id"] == 73
                for method, body in updates
                if method == "editMessageText"
            )

    asyncio.run(process())
    assert len(model_calls) == 4
    assert len(db.snapshot("default")["tasks"]) == 1


def test_owner_finds_named_and_latest_web_tasks_and_bot_types_during_its_turn(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")
    monkeypatch.setenv("BOT_SUPERVISOR_TOKEN", "10001:synthetic-supervisor-test-token")
    monkeypatch.setenv("BOT_DEVOPS_TOKEN", "10006:synthetic-devops-to-test-token")
    outbound = []

    def telegram_api(request):
        outbound.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"ok": True, "result": True})

    async def provider(request):
        await asyncio.sleep(0.03)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Javob tayyor."}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    app = create_app(
        tmp_path,
        llm_transport=httpx.MockTransport(provider),
        telegram_transport=httpx.MockTransport(telegram_api),
    )
    db, runtime, bridge = app.state.db, app.state.runtime, app.state.telegram
    db.save_setting(
        "provider",
        {"encrypted_key": runtime.cipher.encrypt(b"test").decode(), "model": "mock"},
    )
    bridge.connected = True
    now = time.time()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO projects VALUES (?,?,?)",
            ("server-project", "Server tekshiruvi", now),
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)",
            (
                "server-task",
                "server-project",
                "Serverni tekshiramiz",
                "",
                "devops",
                "review",
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO task_host_checks VALUES (?,?,?,?)",
            (
                "server-task",
                "192.0.2.1",
                now,
                json.dumps(
                    {
                        "ram_available_gib": 3,
                        "ram_total_gib": 8,
                        "disk_available_gib": 12,
                        "disk_total_gib": 75,
                        "cpu_idle_pct": 95,
                        "vcpus": 4,
                        "cpu_sample_seconds": 1,
                    }
                ),
            ),
        )

    async def process():
        async with httpx.AsyncClient(transport=bridge.transport) as client:
            for number, text in enumerate(
                (
                    "oxirgi bergan vazifam nima bo'ldi?",
                    "Serverni tekshiramiz deb bergandimu",
                    "@devops Disk limiti qanaqa ishlaydi?",
                ),
                1,
            ):
                bridge.accept_updates(
                    [
                        {
                            "update_id": number,
                            "message": {
                                "message_id": number,
                                "from": {"id": 123},
                                "chat": {"id": -700, "type": "group"},
                                "date": int(now),
                                "text": text,
                            },
                        }
                    ]
                )
                await bridge.handle(
                    client, bridge.pending("telegram_inbox", "queued", "processing")
                )
            job = runtime.next_job()
            assert job["agent_id"] == "devops"
            await runtime.execute(job)
            assert runtime.next_job() is None

    asyncio.run(process())
    assert len(outbound) == 1
    assert outbound[0][0].startswith("/bot10006:") and outbound[0][0].endswith(
        "/sendChatAction"
    )
    assert outbound[0][1] == {"chat_id": -700, "action": "typing"}
    with db.connect() as conn:
        messages = conn.execute(
            "SELECT text FROM telegram_outbox WHERE reply_to IN (1,2)"
        ).fetchall()
    assert len(messages) == 2
    assert all("Server tekshiruvi" in m[0] and "12 / 75 GiB" in m[0] for m in messages)


def test_short_owner_followups_recover_studio_task_and_call_devops(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("APP_PUBLIC_URL", "https://studio.example")
    monkeypatch.setenv("PIXEL_SERVER_IP", "192.0.2.1")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")

    def public(request):
        assert str(request.url) == "https://studio.example/health/ready"
        return httpx.Response(200, json={"status": "ready"})

    app = create_app(tmp_path, telegram_transport=httpx.MockTransport(public))
    bridge = app.state.telegram
    db = app.state.db
    now = time.time()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO projects VALUES (?,?,?)", ("server", "Server tekshiruvi", now)
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)",
            (
                "check",
                "server",
                "Serverni tekshiramiz",
                "",
                "devops",
                "review",
                now,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO task_host_checks VALUES (?,?,?,?)",
            (
                "check",
                "192.0.2.1",
                now,
                json.dumps(
                    {
                        "ram_available_gib": 4,
                        "ram_total_gib": 8,
                        "disk_available_gib": 12,
                        "disk_total_gib": 75,
                        "cpu_idle_pct": 95,
                        "vcpus": 4,
                        "cpu_sample_seconds": 1,
                    }
                ),
            ),
        )
        conn.execute(
            "INSERT INTO telegram_outbox VALUES (?,?,?,?,?,'sent',?,?)",
            (
                "old-reply",
                "supervisor",
                -700,
                3,
                "Server tekshiruvi bo‘yicha bu chatda natija yo‘q.",
                now,
                4,
            ),
        )

    inputs = [
        "Tekshiruv bajarilgan ekanmi?",
        "Webdan ko‘rchi",
        "Tashqaridan javob berish bermasliginiyam bilolmaysanmi shunda?",
        "DevOpsdan so‘ra 🤦🏻‍♂️",
        "DevOps qani chatga aloqaga chiqsin!",
    ]

    async def process():
        async with httpx.AsyncClient(transport=bridge.transport) as client:
            for n, text in enumerate(inputs, 10):
                msg = {
                    "message_id": n,
                    "date": int(now),
                    "text": text,
                    "chat": {"id": -700, "type": "group"},
                    "from": {"id": 123},
                }
                if n == 10:
                    msg["reply_to_message"] = {"message_id": 4}
                bridge.accept_updates([{"update_id": n, "message": msg}])
                await bridge.handle(
                    client, bridge.pending("telegram_inbox", "queued", "processing")
                )

    asyncio.run(process())
    with db.connect() as conn:
        replies = conn.execute(
            "SELECT agent_id,text FROM telegram_outbox WHERE reply_to>=10 ORDER BY reply_to"
        ).fetchall()
    assert len(replies) == 5
    assert all("Server o‘lchovi" in row["text"] for row in replies[:2])
    assert "HTTP 200" in replies[2]["text"] and "server tarmog‘i" in replies[2]["text"]
    assert replies[3]["agent_id"] == "devops" and "HTTP 200" in replies[3]["text"]
    assert tuple(replies[4]) == ("devops", "Shu yerdaman. Nima gap?")


def test_role_pollers_deliver_mentions_and_replies_once_during_quiet_hours(
    tmp_path, monkeypatch
):
    class Night(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 12, 5, 1, tzinfo=tz)

    monkeypatch.setattr("backend.telegram.datetime", Night)
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "1")
    identifiers = {role: 10001 + i for i, role in enumerate(ROLES)}
    bot_roles = {str(bot_id): role for role, bot_id in identifiers.items()}
    for role, bot_id in identifiers.items():
        monkeypatch.setenv(
            f"BOT_{role.upper()}_TOKEN", f"{bot_id}:synthetic-role-testing-token"
        )
    group = {"id": -700, "type": "group"}
    base = {"chat": group, "date": int(time.time()), "from": {"id": 123}}
    launch = asyncio.Event()
    sent = []

    def update(i, text, **extra):
        return {
            "update_id": i,
            "message": {**base, "message_id": i, "text": text, **extra},
        }

    qa_reply = {
        "chat": group,
        "message_id": 55,
        "from": {"id": identifiers["qa"], "is_bot": True},
    }
    inbox = {
        "supervisor": [
            update(61, "bizni devops qani?"),
            update(62, "@devops_bot, salom"),
            update(65, "Jamoa haqida oddiy gap"),
        ],
        "devops": [
            update(81, "bizni devops qani?"),
            update(82, "@devops_bot, salom"),
        ],
        "qa": [
            update(63, "Qaysi test kerak?", reply_to_message=qa_reply),
            update(66, "@qa_bot Qaysi test yetmayapti?"),
        ],
        "developer": [update(64, "/task@developer_bot Sinov taklifi")],
    }

    async def telegram_api(request):
        ident, method = request.url.path[4:].split("/", 1)
        role = bot_roles[ident.partition(":")[0]]
        payload = json.loads(request.content)
        if method == "getMe":
            result = {"username": f"{role}_bot"}
        elif method == "getChat":
            result = group
        elif method == "getUpdates":
            await launch.wait()
            result = [
                item
                for item in inbox.get(role, ())
                if item["update_id"] >= payload["offset"]
            ]
        elif method == "sendMessage":
            sent.append(
                (
                    role,
                    payload.get("reply_parameters", {}).get("message_id"),
                    payload["text"],
                )
            )
            result = {"message_id": 1000 + len(sent)}
        else:
            raise AssertionError(method)
        return httpx.Response(200, json={"ok": True, "result": result})

    def model_api(_request):
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "**Test** tayyor."}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            },
        )

    app = create_app(
        tmp_path,
        llm_transport=httpx.MockTransport(model_api),
        telegram_transport=httpx.MockTransport(telegram_api),
    )
    bridge, db, runtime = app.state.telegram, app.state.db, app.state.runtime
    db.save_setting(
        "provider",
        {"encrypted_key": runtime.cipher.encrypt(b"test").decode(), "model": "mock"},
    )

    async def process():
        await bridge.start()
        try:
            while len(bridge.usernames) != len(ROLES):
                await asyncio.sleep(0.01)
            launch.set()
            while len(db.snapshot("default")["jobs"]) != 3:
                await asyncio.sleep(0.01)
            for _ in range(3):
                await runtime.execute(runtime.next_job())
            while not any(role == "qa" and source == 66 for role, source, _ in sent):
                await asyncio.sleep(0.01)
            assert bridge.state()["online_roles"] == list(ROLES)
        finally:
            await bridge.stop()

    async def run():
        await asyncio.wait_for(process(), timeout=5)

    asyncio.run(run())
    assert [entry for entry in sent if entry[0] == "devops"] == [
        ("devops", 81, "Shu yerdaman. Nima gap?"),
        ("devops", 82, "Salom, eshitaman."),
    ]
    assert ("qa", 63, "<b>Test</b> tayyor.") in sent
    assert ("qa", 66, "<b>Test</b> tayyor.") in sent
    assert not any(source == 65 for _, source, _ in sent)
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM telegram_inbox").fetchone()[0] == 6
        task = conn.execute("SELECT agent_id,title FROM tasks").fetchone()
        assert tuple(task) == ("developer", "Sinov taklifi")
    assert app.state.runtime.next_job() is None


def test_basic_group_matches_two_identical_messages_without_collapsing_both(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    app = create_app(tmp_path)
    bridge, db = app.state.telegram, app.state.db
    msg = {
        "chat": {"id": -700, "type": "group"},
        "from": {"id": 123},
        "date": int(time.time()),
        "text": "bizi DevOps qani?",
    }
    for role, ids in [("supervisor", (10, 11)), ("devops", (11, 12))]:
        bridge.accept_updates(
            [{"update_id": n, "message": {**msg, "message_id": n}} for n in ids],
            role,
        )
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM telegram_inbox").fetchone()[0] == 2
        for index, role_ids in enumerate(((10, 11), (11, 12)), 1):
            assert sorted(
                row["message_id"]
                for row in conn.execute(
                    "SELECT message_id FROM telegram_message_copies WHERE inbox_id=?",
                    (index,),
                )
            ) == list(role_ids)


def test_telegram_peer_review_and_verified_owner_ping_are_bounded(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-100700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")
    monkeypatch.setenv("TELEGRAM_AUTO_PEER", "1")
    monkeypatch.setenv("TELEGRAM_OWNER_MENTIONS", "1")
    for index, role in enumerate(ROLES, 1):
        monkeypatch.setenv(
            f"BOT_{role.upper()}_TOKEN", f"1000{index}:synthetic-role-test-token"
        )
    sent = []
    prompts = []

    def telegram_api(request):
        assert request.url.path.endswith("/sendMessage")
        payload = json.loads(request.content)
        sent.append((request.url.path.split(":")[0].removeprefix("/bot"), payload))
        return httpx.Response(
            200, json={"ok": True, "result": {"message_id": 100 + len(sent)}}
        )

    def model_api(request):
        messages = json.loads(request.content)["messages"]
        system = messages[0]["content"]
        prompts.append(system)
        if "Developer" in system:
            text = "Avval saqlash so‘rovi nechta ketayotganini ko‘ramiz.\n[[peer:qa]]"
        elif "Reply to your teammate" in messages[-1]["content"]:
            assert any("Colleague developer" in item["content"] for item in messages)
            text = "Ikki marta bosib ham tekshiring.\n[[peer:devops]]"
        else:
            text = (
                "Bu @wrong_owner dagi ish. Faqat admin ko‘radimi?\n[[owner:decision]]"
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 4},
            },
        )

    app = create_app(
        tmp_path,
        llm_transport=httpx.MockTransport(model_api),
        telegram_transport=httpx.MockTransport(telegram_api),
    )
    bridge, db, runtime = app.state.telegram, app.state.db, app.state.runtime
    bridge.online.update(ROLES)
    db.save_setting(
        "provider",
        {"encrypted_key": runtime.cipher.encrypt(b"test").decode(), "model": "mock"},
    )

    async def run():
        async with httpx.AsyncClient(transport=bridge.transport) as client:
            for i, text in enumerate(
                (
                    "@developer Saqlash ikki marta ketyapti, nima qilamiz?",
                    "@developer So‘rovni yana bir ko‘r",
                    "@qa Bu hisobot kimlarga chiqsin, talabi ham yo‘q ekan",
                    "@qa Shu ro‘yxatni kimlarga ochamiz, hal qilib bering",
                ),
                1,
            ):
                bridge.accept_updates(
                    [
                        {
                            "update_id": i,
                            "message": {
                                "message_id": i,
                                "date": int(time.time()),
                                "text": text,
                                "chat": {"id": -100700, "type": "supergroup"},
                                "from": {"id": 123, "username": "verified_owner"},
                            },
                        }
                    ]
                )
                await bridge.handle(
                    client, bridge.pending("telegram_inbox", "queued", "processing")
                )
                while job := runtime.next_job():
                    await runtime.execute(job)
                    while out := bridge.pending("telegram_outbox", "queued", "sending"):
                        await bridge.deliver(client, out)

    asyncio.run(run())
    assert [bot for bot, _ in sent] == ["10002", "10003", "10002", "10003", "10003"]
    assert sent[1][1]["reply_parameters"]["message_id"] == 101
    assert "[[peer:" not in sent[0][1]["text"]
    assert "[[peer:ROLE]]" in prompts[0]
    assert "[[peer:ROLE]]" not in prompts[1]
    assert '<a href="tg://user?id=123">@verified_owner</a>' in sent[3][1]["text"]
    assert "@wrong_owner" not in sent[3][1]["text"]
    assert "tg://user?" not in sent[4][1]["text"]
    with db.connect() as conn:
        assert conn.execute(
            "SELECT SUM(automatic_peer),SUM(owner_ping) FROM telegram_delivery_context"
        ).fetchone()[:] == (1, 1)
        assert not conn.execute(
            "SELECT 1 FROM messages WHERE text LIKE '%[[%'"
        ).fetchone()


def test_hint_is_read_from_first_or_last_line_only():
    from backend.telegram_dialogue import extract_hint

    assert extract_hint("[[peer:qa]]\nJavob") == ("Javob", "peer", "qa")
    assert extract_hint("Javob\n[[owner:decision]]") == ("Javob", "owner", "decision")
    assert extract_hint("Javob [[peer:qa]] yana\nIkkinchi") == (
        "Javob  yana\nIkkinchi",
        "",
        "",
    )
    assert extract_hint("[[peer:qa]]\nJavob\n[[peer:devops]]")[1:] == ("", "")


def test_owner_can_invite_a_colleague_in_plain_words():
    from backend.telegram_context import requested_peer

    assert requested_peer("Developer ham buni tekshirsin") == "developer"
    assert requested_peer("DevOps, QA ham bu haqda fikr bersin") == "qa"
    assert requested_peer("Salom, qalaysizlar") is None


def test_server_resource_question_goes_to_devops_with_live_numbers(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "-700")
    monkeypatch.setenv("OWNER_TELEGRAM_USER_ID", "123")
    monkeypatch.setenv("TELEGRAM_QUIET_HOURS", "0")
    monkeypatch.setenv("PIXEL_TASK_HOST_CHECKS", "1")
    seen = []

    async def sampler():
        return {
            "ram_total_gib": 8.0,
            "ram_available_gib": 5.5,
            "disk_total_gib": 80.0,
            "disk_available_gib": 40.0,
            "cpu_idle_pct": 90.0,
            "cpu_sample_seconds": 1,
            "vcpus": 4,
        }

    def model_api(request):
        seen.append(json.loads(request.content)["messages"])
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "RAM 2.5 GiB band."}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3},
            },
        )

    app = create_app(tmp_path, llm_transport=httpx.MockTransport(model_api))
    bridge, db, runtime = app.state.telegram, app.state.db, app.state.runtime
    runtime.host_sampler = sampler
    db.save_setting(
        "provider",
        {"encrypted_key": runtime.cipher.encrypt(b"test").decode(), "model": "mock"},
    )
    bridge.accept_updates(
        [
            {
                "update_id": 1,
                "message": {
                    "chat": {"id": -700, "type": "group"},
                    "from": {"id": 123},
                    "date": int(time.time()),
                    "message_id": 5,
                    "text": "Serverimni tekshirib beringlar RAM qancha band hozir?",
                },
            }
        ]
    )

    async def run():
        async with httpx.AsyncClient() as client:
            with db.connect() as conn:
                update = dict(
                    conn.execute("SELECT * FROM telegram_inbox LIMIT 1").fetchone()
                )
            await bridge.handle(client, update)
        await runtime.execute(runtime.next_job())

    asyncio.run(run())
    with db.connect() as conn:
        job = conn.execute("SELECT agent_id FROM jobs").fetchone()
    assert job["agent_id"] == "devops"
    assert "RAM used 2.50 of 8.00 GiB" in json.dumps(seen[0])
