package org.registerid.face;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
import org.junit.jupiter.api.Test;
import org.keycloak.util.JsonSerialization;

class FaceLoginAuthenticatorTest {
    private static final String RESULT = "{\"probeDescriptor\":[0.1,-0.2],"
        + "\"liveness\":{\"challengeId\":\"c1\",\"engine\":\"face-api-128\",\"blinkCount\":0,"
        + "\"sweepYaws\":[-0.4,-0.2,0,0.2,0.4]}}";

    @Test
    void aUserWithAFaceGetsTheFaceStep() {
        assertTrue(FaceLoginAuthenticator.hasFace("true", false));
        assertTrue(FaceLoginAuthenticator.hasFace("true", true));
    }

    @Test
    void keycloakMayAlwaysListTheFaceStep() {
        // A false answer makes Keycloak 16 show "credential setup required" after "Try another way".
        assertTrue(new FaceLoginAuthenticator().configuredFor(null, null, null));
    }

    @Test
    void aUserWithoutAFaceGetsThePassword() {
        assertFalse(FaceLoginAuthenticator.hasFace("false", true));
        assertFalse(FaceLoginAuthenticator.hasFace("false", false));
    }

    @Test
    void anOlderUserWithoutTheAttributeIsAFaceUserUnlessItHasAPassword() {
        assertTrue(FaceLoginAuthenticator.hasFace(null, false));
        assertFalse(FaceLoginAuthenticator.hasFace(null, true));
        assertFalse(FaceLoginAuthenticator.hasFace(" ", true));
    }

    @Test
    void theFaceMustBelongToTheUinTypedOnTheKeycloakPage() {
        assertTrue(FaceLoginAuthenticator.sameUser("4691579856", "4691579856"));
    }

    @Test
    void aFaceAcceptedForAnotherUinIsRefused() {
        // UIN A typed on Keycloak's page, face of UIN B scanned: refused.
        assertFalse(FaceLoginAuthenticator.sameUser("4691579856", "3612796083"));
    }

    @Test
    void aMissingUserOrAnswerIsRefused() {
        assertFalse(FaceLoginAuthenticator.sameUser(null, "4691579856"));
        assertFalse(FaceLoginAuthenticator.sameUser(" ", " "));
        assertFalse(FaceLoginAuthenticator.sameUser("4691579856", null));
    }

    @Test
    void theCheckUsesTheFirstStageUin() throws Exception {
        Map<?, ?> body = JsonSerialization.readValue(FaceLoginAuthenticator.checkBody("4691579856", RESULT), Map.class);
        assertEquals("4691579856", body.get("uin"));
        assertEquals(3, body.size());
        assertTrue(body.containsKey("probeDescriptor"));
        assertTrue(body.containsKey("liveness"));
    }

    @Test
    void theBrowserCannotChooseTheUin() throws Exception {
        String forged = "{\"uin\":\"3612796083\"," + RESULT.substring(1);
        Map<?, ?> body = JsonSerialization.readValue(FaceLoginAuthenticator.checkBody("4691579856", forged), Map.class);
        assertEquals("4691579856", body.get("uin"));
    }

    @Test
    void anUnusableResultIsRefused() {
        assertNull(FaceLoginAuthenticator.checkBody("4691579856", null));
        assertNull(FaceLoginAuthenticator.checkBody("4691579856", ""));
        assertNull(FaceLoginAuthenticator.checkBody("4691579856", "not json"));
        assertNull(FaceLoginAuthenticator.checkBody("4691579856", "[1,2]"));
        assertNull(FaceLoginAuthenticator.checkBody("4691579856", "{\"probeDescriptor\":\"x\",\"liveness\":{}}"));
        assertNull(FaceLoginAuthenticator.checkBody(null, RESULT));
    }

    @Test
    void anAcceptedReplyCarriesTheUsername() {
        FaceLoginAuthenticator.Reply reply = FaceLoginAuthenticator.reply(200, "{\"accepted\":true,\"username\":\"4691579856\"}");
        assertTrue(reply.accepted);
        assertEquals("4691579856", reply.username);
    }

    @Test
    void aRefusedReplyKeepsItsMessage() {
        FaceLoginAuthenticator.Reply reply = FaceLoginAuthenticator.reply(200, "{\"accepted\":false,\"message\":\"The face did not match this ID.\"}");
        assertFalse(reply.accepted);
        assertNull(reply.username);
        assertEquals("The face did not match this ID.", reply.message);
    }

    @Test
    void aWrongSecretOrBrokenReplyIsRefused() {
        assertFalse(FaceLoginAuthenticator.reply(401, "{\"accepted\":false}").accepted);
        assertNull(FaceLoginAuthenticator.reply(401, "{\"message\":\"x\"}").message);
        assertFalse(FaceLoginAuthenticator.reply(200, "not json").accepted);
        assertFalse(FaceLoginAuthenticator.reply(500, "{\"accepted\":true,\"username\":\"1\"}").accepted);
    }
}
