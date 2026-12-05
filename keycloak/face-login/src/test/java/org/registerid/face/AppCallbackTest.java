package org.registerid.face;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class AppCallbackTest {
    @Test
    void citizenCallbackSelectsFaceLogin() {
        assertTrue(AppCallback.matches("http://localhost:8000/api/login/callback"));
        assertTrue(AppCallback.matches("https://register.example/api/login/callback?state=abc"));
    }

    @Test
    void staffCallbackSelectsFaceLoginToo() {
        assertTrue(AppCallback.matches("http://localhost:8000/api/desk/login/callback"));
        assertTrue(AppCallback.matches("https://register.example/api/desk/login/callback?notice=failed"));
    }

    @Test
    void otherAddressesKeepTheirOwnLogin() {
        assertFalse(AppCallback.matches(null));
        assertFalse(AppCallback.matches(" "));
        assertFalse(AppCallback.matches("http://localhost:8000/api/login/callback/extra"));
        assertFalse(AppCallback.matches("https://admin.example/admin-ui/callback"));
    }

    @Test
    void usernameParserReadsOnlyTheUsernameField() {
        assertEquals("1234567890", FaceLoginAuthenticator.username("{\"username\":\"1234567890\"}"));
        assertNull(FaceLoginAuthenticator.username("{\"detail\":\"login code was not accepted\"}"));
    }

    @Test
    void redeemUsesTheInternalAddressWhenSet() {
        assertEquals("http://app:8000", FaceLoginAuthenticator.redeemBase("http://app:8000", "http://localhost:8000"));
        assertEquals("http://localhost:8000", FaceLoginAuthenticator.redeemBase("", "http://localhost:8000"));
        assertEquals("http://localhost:8000", FaceLoginAuthenticator.redeemBase(null, "http://localhost:8000"));
    }
}
