"""
Comprehensive Automated Test Suite for OmniMeet AI
Tests meeting creation/joining, unique ID generation, SQLite persistence,
LiveKit token issuance, action items CRUD, and Copilot grounded intelligence.
"""

import os
import sys
import json
import pytest
from pathlib import Path

# Add backend directory to path
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import database
import meeting_utils
import livekit_service
import main
from copilot_engine import OmniCopilotEngine
from translator_engine import TranslationEngine
from main import app
from fastapi.testclient import TestClient

client = TestClient(app)


# ==============================================================================
# 1. Meeting Code & Identifier Utilities
# ==============================================================================

def test_meeting_code_generation():
    """Verifies that generated codes follow the 3-4-3 format and have high entropy."""
    code1 = meeting_utils.generate_meeting_code()
    code2 = meeting_utils.generate_meeting_code()
    assert code1 != code2
    parts = code1.split("-")
    assert len(parts) == 3
    assert len(parts[0]) == 3
    assert len(parts[1]) == 4
    assert len(parts[2]) == 3
    assert meeting_utils.is_valid_meeting_code(code1)


def test_meeting_id_generation():
    """Verifies unique, URL-safe random meeting ID creation."""
    id1 = meeting_utils.generate_meeting_id()
    id2 = meeting_utils.generate_meeting_id()
    assert id1 != id2
    assert id1.startswith("mtg-")
    assert meeting_utils.is_valid_meeting_code(id1)


def test_meeting_code_normalization():
    """Verifies normalization handles raw codes, URLs with /meet/, and ?room= params."""
    assert meeting_utils.normalize_meeting_code("abc-defg-hij") == "abc-defg-hij"
    assert meeting_utils.normalize_meeting_code("https://omnimeet.app/meet/abc-defg-hij") == "abc-defg-hij"
    assert meeting_utils.normalize_meeting_code("http://localhost:8000/?room=abc-defg-hij") == "abc-defg-hij"
    assert meeting_utils.normalize_meeting_code("  ABC-DEFG-HIJ  ") == "abc-defg-hij"


# ==============================================================================
# 2. SQLite Database Persistence
# ==============================================================================

def test_meeting_persistence_lifecycle():
    """Verifies meeting creation, lookup by code, ending, and deletion in SQLite."""
    m_id = "test-mtg-" + meeting_utils.generate_meeting_id()
    code = meeting_utils.generate_meeting_code()
    created = database.create_meeting(m_id, code, "Test Strategy Session", "Alex")

    assert created["id"] == m_id
    assert created["code"] == code
    assert created["isActive"] is True

    # Lookup by ID
    by_id = database.get_meeting(m_id)
    assert by_id is not None
    assert by_id["title"] == "Test Strategy Session"

    # Lookup by Code
    by_code = database.get_meeting(code)
    assert by_code is not None
    assert by_code["id"] == m_id

    # End meeting
    assert database.end_meeting(m_id) is True
    ended = database.get_meeting(m_id)
    assert ended["isActive"] is False
    assert ended["endedAt"] is not None

    # Delete meeting
    assert database.delete_meeting_records(m_id) is True
    assert database.get_meeting(m_id) is None


def test_transcript_persistence():
    """Verifies transcripts are persistently saved and retrieved in order."""
    m_id = "test-transcript-room-1"
    sub1 = database.save_transcript(
        transcript_id="sub_test_1",
        meeting_id=m_id,
        sender_id="usr_1",
        sender_name="Maria",
        original_text="Buenos dias a todos.",
        translated_text="Good morning everyone.",
        source_lang="es",
        target_lang="en",
        timestamp=1000
    )
    sub2 = database.save_transcript(
        transcript_id="sub_test_2",
        meeting_id=m_id,
        sender_id="usr_2",
        sender_name="Kenji",
        original_text="おはようございます",
        translated_text="Good morning",
        source_lang="ja",
        target_lang="en",
        timestamp=2000
    )

    records = database.get_meeting_transcripts(m_id)
    assert len(records) >= 2
    assert any(r["senderName"] == "Maria" and "Buenos dias" in r["originalText"] for r in records)
    assert any(r["senderName"] == "Kenji" and "Good morning" in r["translatedText"] for r in records)


def test_chat_persistence():
    """Verifies chat messages persist across meetings."""
    m_id = "test-chat-room-1"
    msg = database.save_chat_message(
        msg_id="chat_1",
        meeting_id=m_id,
        sender_id="usr_1",
        sender_name="Maria",
        message="I have uploaded the design document to the shared drive."
    )
    assert msg["message"] == "I have uploaded the design document to the shared drive."

    chat_history = database.get_meeting_chat_messages(m_id)
    assert len(chat_history) >= 1
    assert any(c["senderName"] == "Maria" for c in chat_history)


def test_action_items_persistence():
    """Verifies action items can be added, updated, and queried from SQLite."""
    m_id = "test-action-room-1"
    item = database.save_action_item({
        "id": "act_test_100",
        "meetingId": m_id,
        "task": "Finalize localization deployment scripts",
        "assignee": "Dev Team",
        "priority": "high",
        "completed": False
    })
    assert item["task"] == "Finalize localization deployment scripts"
    assert item["completed"] is False

    # Update completion
    updated = database.update_action_item(m_id, "act_test_100", {"completed": True})
    assert updated is not None
    assert updated["completed"] is True

    # Retrieve all
    items = database.get_meeting_action_items(m_id)
    target = next((i for i in items if i["id"] == "act_test_100"), None)
    assert target is not None
    assert target["completed"] is True


# ==============================================================================
# 3. Media & LiveKit Service Configuration
# ==============================================================================

def test_ice_servers_configuration():
    """Verifies default public STUN servers are always provided."""
    ice_servers = livekit_service.get_ice_servers()
    assert len(ice_servers) >= 1
    stun_urls = [s["urls"] for s in ice_servers if "urls" in s]
    assert any("stun:" in str(u) for u in stun_urls)


def test_livekit_token_fallback():
    """Verifies that when LiveKit is unconfigured, fallback mode is cleanly reported."""
    config = livekit_service.get_media_transport_config("demo-room", "usr_1", "Test User")
    assert "mode" in config
    assert "iceServers" in config
    assert isinstance(config["iceServers"], list)


def test_livekit_requires_an_explicit_valid_websocket_url(monkeypatch):
    """Missing or malformed LiveKit URLs must not be reported as configured."""
    monkeypatch.setattr(livekit_service, "LIVEKIT_API_KEY", "test-key")
    monkeypatch.setattr(livekit_service, "LIVEKIT_API_SECRET", "test-secret")

    monkeypatch.setattr(livekit_service, "LIVEKIT_URL", "")
    assert livekit_service.is_livekit_configured() is False
    assert livekit_service.get_media_transport_config("room", "user", "Guest")["mode"] == "p2p_mesh"

    monkeypatch.setattr(livekit_service, "LIVEKIT_URL", "https://livekit.example.com")
    assert livekit_service.is_livekit_configured() is False

    monkeypatch.setattr(livekit_service, "LIVEKIT_URL", "wss://livekit.example.com")
    assert livekit_service.is_livekit_configured() is True


# ==============================================================================
# 4. FastAPI REST Endpoints Integration
# ==============================================================================

def test_health_endpoint():
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "online"
    assert "database_persistence" in data


def test_frontend_routes_serve_the_complete_meeting_client():
    """Meeting links and their versioned client assets must load for guests."""
    home = client.get("/")
    meeting = client.get("/meet/abc-defg-hij")
    assert home.status_code == 200
    assert meeting.status_code == 200
    assert 'href="/style.css?v=' in meeting.text
    assert 'src="/app.js?v=' in meeting.text

    scripts = client.get("/app.js")
    styles = client.get("/style.css")
    assert scripts.status_code == 200
    assert styles.status_code == 200
    assert "function handleJoinMeeting(" in scripts.text
    assert "function handleLeaveCall(" in scripts.text
    assert "function submitCopilotQuestion(" in scripts.text
    assert "async function translateTextDetailed(" in scripts.text
    assert "Translation unavailable" in scripts.text
    assert "bonjour|merci|réunion|tous|bienvenue|aujourd" in scripts.text
    assert "Speech recognition is unavailable in this browser" in scripts.text
    assert "rec.onend = () =>" in scripts.text
    assert "Object.assign(transcriptRecord, data)" in scripts.text


def test_translation_endpoint_reports_unavailable_provider(monkeypatch):
    """A missing translation provider must be reported instead of faking a translation."""
    monkeypatch.setattr(main, "translation_engine", None)
    res = client.post("/api/translate", json={
        "text": "Bonjour tout le monde",
        "sourceLanguage": "fr",
        "targetLanguage": "en",
    })
    assert res.status_code == 200
    assert res.json() == {"translatedText": "Bonjour tout le monde", "translated": False}


def test_translation_endpoint_rejects_unchanged_text_as_a_translation(monkeypatch):
    """A provider returning the source verbatim must not be shown as translated."""
    class IdentityProvider:
        def translate(self, text, _source, _target):
            return {"translated_text": text}

    monkeypatch.setattr(main, "translation_engine", IdentityProvider())
    res = client.post("/api/translate", json={
        "text": "Bonjour à tous, bienvenue à la réunion d'aujourd'hui.",
        "sourceLanguage": "es",
        "targetLanguage": "en",
    })
    assert res.status_code == 200
    assert res.json() == {
        "translatedText": "Bonjour à tous, bienvenue à la réunion d'aujourd'hui.",
        "translated": False,
    }


def test_google_cloud_translation_uses_server_side_api_key(monkeypatch):
    """The optional paid provider runs only when explicitly selected."""
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps({"data": {"translations": [{"translatedText": "Hello everyone"}]}}).encode()

    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["body"] = json.loads(request.data.decode())
        seen["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setenv("TRANSLATION_PROVIDER", "google")
    engine = TranslationEngine()
    engine.google_cloud_api_key = "test-only-key"
    result = engine.translate("Bonjour tout le monde", "fr", "en")

    assert result["translated_text"] == "Hello everyone"
    assert "translation.googleapis.com/language/translate/v2" in seen["url"]
    assert "test-only-key" in seen["url"]
    assert seen["body"] == {"q": "Bonjour tout le monde", "target": "en", "format": "text", "source": "fr"}
    assert seen["timeout"] == 6.0


def test_argos_is_the_default_free_translation_provider(monkeypatch):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "argos")
    engine = TranslationEngine()
    monkeypatch.setattr(engine, "_translate_with_argos", lambda *_args: "Hola a todos")
    monkeypatch.setattr(engine, "_translate_with_google_cloud", lambda *_args: pytest.fail("paid provider called"))

    result = engine.translate("Hello everyone", "en", "es")
    assert engine.translation_provider == "argos"
    assert result["translated_text"] == "Hola a todos"


def test_argos_installs_a_missing_pair_on_first_use(monkeypatch):
    from types import ModuleType, SimpleNamespace

    installed = set()

    class FakeTranslation:
        def translate(self, _text):
            return "Bonjour le monde"

    class FakeLanguage:
        def __init__(self, code):
            self.code = code

        def get_translation(self, target):
            return FakeTranslation() if (self.code, target.code) in installed else None

    class FakeAvailablePackage:
        from_code = "en"
        to_code = "fr"

        def install(self):
            installed.add((self.from_code, self.to_code))

    class FakePackageModule:
        def get_available_packages(self):
            return [FakeAvailablePackage()]

        def get_installed_packages(self):
            return [SimpleNamespace(from_code=source, to_code=target) for source, target in installed]

    fake_translate = SimpleNamespace(
        get_language_from_code=lambda code: FakeLanguage(code),
        get_installed_languages=SimpleNamespace(cache_clear=lambda: None),
    )
    fake_argos = ModuleType("argostranslate")
    fake_argos.package = FakePackageModule()
    fake_argos.translate = fake_translate
    monkeypatch.setitem(sys.modules, "argostranslate", fake_argos)

    engine = TranslationEngine()
    assert engine._translate_with_argos("Hello world", "en", "fr") == "Bonjour le monde"
    assert ("en", "fr") in installed


def test_webrtc_config_endpoint():
    res = client.get("/api/config/webrtc")
    assert res.status_code == 200
    data = res.json()
    assert "iceServers" in data


def test_meeting_creation_and_lookup_api():
    # 1. Create meeting
    res = client.post("/api/meetings", json={"title": "Sprint Review 42", "createdBy": "Sarah"})
    assert res.status_code == 200
    created = res.json()
    assert "id" in created
    assert "code" in created
    assert created["title"] == "Sprint Review 42"
    assert created["createdBy"] == "Sarah"

    # 2. Look up by code
    res_code = client.get(f"/api/meetings/{created['code']}")
    assert res_code.status_code == 200
    assert res_code.json()["id"] == created["id"]

    # 3. Look up by ID
    res_id = client.get(f"/api/meetings/{created['id']}")
    assert res_id.status_code == 200
    assert res_id.json()["code"] == created["code"]

    # 4. Unknown code returns 404
    res_unknown = client.get("/api/meetings/non-existent-code-999")
    assert res_unknown.status_code == 404


@pytest.fixture
def shared_client():
    """Entering the client puts every socket on one event loop, so broadcasts between them arrive."""
    with TestClient(app) as entered:
        yield entered


def receive_until(ws, event_type, limit=10):
    """Returns the next event of one type, skipping unrelated room traffic."""
    for _ in range(limit):
        event = ws.receive_json()
        if event["type"] == event_type:
            return event
    pytest.fail(f"No {event_type} event received")


def test_chat_message_reaches_the_room_and_its_history(shared_client):
    """A chat message is delivered as plain text and replayed to late joiners."""
    room = shared_client.post("/api/meetings", json={}).json()["id"]
    with shared_client.websocket_connect(f"/ws/room/{room}/usr_ana?name=Ana") as ana:
        with shared_client.websocket_connect(f"/ws/room/{room}/usr_ben?name=Ben") as ben:
            ana.send_json({"type": "chat_message", "id": f"msg_{room}", "message": "  Hello Ben  "})
            received = receive_until(ben, "chat_message")
            assert received["message"] == "Hello Ben"
            assert received["senderName"] == "Ana"

        with shared_client.websocket_connect(f"/ws/room/{room}/usr_late?name=Late") as late:
            history = late.receive_json()["chatMessages"]
            assert [m["message"] for m in history] == ["Hello Ben"]


def test_malformed_events_do_not_end_the_connection(shared_client):
    """One bad event must be skipped without dropping the participant."""
    room = shared_client.post("/api/meetings", json={}).json()["id"]
    with shared_client.websocket_connect(f"/ws/room/{room}/usr_ana?name=Ana") as ana:
        assert ana.receive_json()["type"] == "room_state"
        for bad in (["not", "an", "object"], {"type": "chat_message", "message": {"text": "old shape"}},
                    {"type": "speech_utterance", "text": None}):
            ana.send_json(bad)
        ana.send_json({"type": "chat_message", "id": f"ok_{room}", "message": "still here"})
        assert ana.receive_json()["message"] == "still here"


def test_late_close_of_an_old_socket_keeps_the_reconnected_user(shared_client):
    """After a quick reconnect the old socket can close last. That must not remove the new one."""
    room = shared_client.post("/api/meetings", json={}).json()["id"]
    url = f"/ws/room/{room}/usr_ben?name=Ben"
    old_socket = shared_client.websocket_connect(url).__enter__()
    receive_until(old_socket, "room_state")
    with shared_client.websocket_connect(url) as new_socket:
        receive_until(new_socket, "room_state")
        old_socket.__exit__(None, None, None)  # waits until the server has finished with it
        assert "usr_ben" in main.manager.rooms.get(room, {})


def test_unavailable_translation_is_not_presented_as_a_translation(monkeypatch, shared_client):
    """Captions must carry the original text and say that no translation exists."""
    monkeypatch.setattr(TranslationEngine, "_translate_with_argos", lambda *_args: None)
    res = shared_client.post("/api/translate", json={
        "text": "Hello everyone", "sourceLanguage": "en", "targetLanguage": "es",
    })
    assert res.json() == {"translatedText": "Hello everyone", "translated": False}

    room = shared_client.post("/api/meetings", json={}).json()["id"]
    with shared_client.websocket_connect(f"/ws/room/{room}/usr_ana?name=Ana&target_lang=es") as ana:
        ana.send_json({"type": "speech_utterance", "text": "Hello everyone", "sourceLanguage": "en"})
        caption = receive_until(ana, "subtitle_stream")
        assert caption["translatedText"] == "Hello everyone"
        assert caption["translationAvailable"] is False


def test_english_translation_is_saved_with_the_transcript(monkeypatch, shared_client):
    """Records and the copilot read the saved English text, so it must survive the meeting."""
    monkeypatch.setattr(TranslationEngine, "_translate_with_argos", lambda _self, _text, _src, tgt: f"translated-{tgt}")
    room = shared_client.post("/api/meetings", json={}).json()["id"]
    with shared_client.websocket_connect(f"/ws/room/{room}/usr_ana?name=Ana&target_lang=fr") as ana:
        ana.send_json({"type": "speech_utterance", "text": "Hola a todos", "sourceLanguage": "es"})
        caption = receive_until(ana, "subtitle_stream")
        assert (caption["translatedText"], caption["translationAvailable"]) == ("translated-fr", True)
    saved = database.get_meeting_transcripts(room)[0]
    assert (saved["originalText"], saved["translatedText"]) == ("Hola a todos", "translated-en")


@pytest.mark.parametrize("text, is_task", [
    ("Hola a todos, gracias", False),
    ("We need tools for this", False),
    ("I will send the report by tomorrow", True),
    ("Please take care of the invoice", True),
    ("I'll share the notes", True),
    ("I will not forget to share the notes", True),
    ("Can you take care of the invoice?", True),
    ("I can't do it today, but I will do it by tomorrow", True),
    ("What we need to do is update the docs", True),
    ("We won't meet. I will send the notes", True),
    ("I will not be there", False),
    ("We don't need to meet", False),
    ("Do we need to meet", False),
    ("So when do we need to leave?", False),
    ("Okay, we will see", False),
])
def test_only_real_commitments_become_action_items(text, is_task):
    found = OmniCopilotEngine().extract_action_items_from_text(text, "Ana", "room")
    assert bool(found) is is_task


def test_database_path_is_configurable():
    """Docker and Render keep data only if SQLITE_DB_PATH is honoured."""
    assert str(database.DB_PATH) == os.environ["SQLITE_DB_PATH"]


def test_summary_of_a_room_without_records_is_empty():
    res = client.post("/api/rooms/never-created-room/generate-summary")
    assert res.status_code == 200
    assert res.json()["totalUtterances"] == 0
    assert database.get_meeting("never-created-room") is None


def test_meeting_records_export():
    from main import copilot
    old_client = copilot.client
    copilot.client = None  # Ensure fast, deterministic local synthesis without network delay
    try:
        m_id = "test-export-" + meeting_utils.generate_meeting_id()
        code = meeting_utils.generate_meeting_code()
        database.create_meeting(m_id, code, "Export Test Meeting", "Host")
        database.save_transcript("t1", m_id, "u1", "Host", "Let's review the product launch date.", timestamp=1000)
        database.save_action_item({
            "id": "act_exp_1",
            "meetingId": m_id,
            "task": "Deliver marketing assets",
            "assignee": "Host",
            "completed": False
        })

        # Retrieve structured records
        res = client.get(f"/api/meetings/{m_id}/records")
        assert res.status_code == 200
        data = res.json()
        assert "transcripts" in data
        assert "actionItems" in data
        assert len(data["transcripts"]) >= 1
        # The records dialog in app.js reads these exact keys.
        assert {"code", "title", "createdAt"} <= data["meeting"].keys()
        assert {"senderName", "sourceLanguage", "originalText", "translatedText"} <= data["transcripts"][0].keys()

        # Retrieve markdown export
        md_res = client.get(f"/api/rooms/{m_id}/export-markdown")
        assert md_res.status_code == 200
        assert "# OmniMeet AI: Minutes of Meeting" in md_res.text
        assert "Deliver marketing assets" in md_res.text
    finally:
        copilot.client = old_client
