package org.registerid.face;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class CitizenCallbackTest {
    @Test
    void citizenCallbackSelectsFaceLogin() {
        assertTrue(CitizenCallback.matches("http://localhost:8000/api/login/callback"));
        assertTrue(CitizenCallback.matches("https://register.example/api/login/callback?state=abc"));
    }

    @Test
    void deskCallbackKeepsThePasswordForm() {
        assertFalse(CitizenCallback.matches("http://localhost:8000/api/desk/login/callback"));
        assertFalse(CitizenCallback.matches("https://register.example/api/desk/login/callback?notice=failed"));
        assertFalse(CitizenCallback.matches(null));
        assertFalse(CitizenCallback.matches(" "));
        assertFalse(CitizenCallback.matches("http://localhost:8000/api/login/callback/extra"));
    }

    @Test
    void usernameParserReadsOnlyTheUsernameField() {
        assertEquals("1234567890", FaceLoginAuthenticator.username("{\"username\":\"1234567890\"}"));
        assertNull(FaceLoginAuthenticator.username("{\"detail\":\"login code was not accepted\"}"));
    }
}
