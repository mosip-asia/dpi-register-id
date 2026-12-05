"""The Desk calls the real MOSIP IDRepo 1.2 shapes (FINDINGS bugs 6-8). HTTP is faked."""

from register_id.cbeff import descriptors_from_cbeff
from register_id.idrepo_client import IDRepoClient
import base64


def _client(monkeypatch, record=True):
    client = IDRepoClient(base_url="http://idrepo.test", enable_inprocess_fallback=False)
    sent = []
    monkeypatch.setattr(client, "get_identity", lambda uin, include_biometrics=False: {"uin": uin} if record else None)

    def exchange(method, path, payload=None):
        sent.append((method, path, payload))
        return True

    monkeypatch.setattr(client, "_exchange", exchange)
    return client, sent


def test_update_sends_the_uin_in_the_body_with_only_the_changed_fields(monkeypatch):
    client, sent = _client(monkeypatch)
    assert client.update_demographics("4691579856", " Khin Khin ", "khin@example.org") is True
    method, path, payload = sent[0]
    assert (method, path) == ("PATCH", "/idrepository/v1/identity/")
    request = payload["request"]
    assert request["registrationId"]
    assert request["identity"] == {
        "UIN": "4691579856",
        "IDSchemaVersion": 0.1,
        "fullName": [{"language": "eng", "value": "Khin Khin"}],
        "email": "khin@example.org",
    }
    assert "documents" not in request


def test_update_without_an_email_leaves_the_email_alone(monkeypatch):
    client, sent = _client(monkeypatch)
    assert client.update_demographics("4691579856", "Khin", "") is True
    assert "email" not in sent[0][2]["request"]["identity"]


def test_delete_face_replaces_it_with_a_blank_face_and_no_match_vectors(monkeypatch):
    client, sent = _client(monkeypatch)
    assert client.delete_face("4691579856") is True
    request = sent[0][2]["request"]
    assert request["identity"]["individualBiometrics"]["value"] == "individualBiometrics_bio.cbeff"
    (document,) = request["documents"]
    assert document["category"] == "individualBiometrics"
    xml = base64.urlsafe_b64decode(document["value"]).decode()
    assert "<BDB>" in xml and "Face" in xml
    assert descriptors_from_cbeff(xml) == []


def test_unknown_uin_is_not_updated(monkeypatch):
    client, sent = _client(monkeypatch, record=False)
    assert client.update_demographics("1", "Nobody") is False
    assert client.delete_face("1") is False
    assert sent == []


def test_a_refused_update_is_tried_once_more_with_a_new_registration_id(monkeypatch):
    client = IDRepoClient(base_url="http://idrepo.test", enable_inprocess_fallback=False)
    monkeypatch.setattr(client, "get_identity", lambda uin, include_biometrics=False: {"uin": uin})
    rids = []

    def exchange(method, path, payload=None):
        rids.append(payload["request"]["registrationId"])
        return len(rids) == 2

    monkeypatch.setattr(client, "_exchange", exchange)
    assert client.update_demographics("4691579856", "Khin") is True
    assert len(rids) == 2


def test_desk_list_uses_the_enrol_log_when_idrepo_has_no_list(monkeypatch):
    from register_id import api

    class RealIdrepo:
        def list_identities(self, limit=50):
            return None

        def get_identity(self, uin, include_biometrics=False):
            return {"uin": uin, "full_name": f"Person {uin}", "email": None}

    events = [
        {"kind": "enroll", "result": "success", "uin": "1111111111"},
        {"kind": "enroll", "result": "failure", "uin": "2222222222"},
        {"kind": "enroll", "result": "success", "uin": "3333333333"},
        {"kind": "authenticate", "result": "success", "uin": "4444444444"},
    ]
    monkeypatch.setattr(api, "list_events", lambda: events)
    rows = api._enrolled_here(RealIdrepo(), limit=50)
    assert [row["uin"] for row in rows] == ["3333333333", "1111111111"]
