package org.registerid.face;

import java.net.URI;

/**
 * True for the register-id login callbacks: citizen (/api/login/callback) and
 * staff (/api/desk/login/callback). Everyone signs in with UIN + face. Other
 * clients in the realm keep their own login.
 */
public final class AppCallback {
    private AppCallback() {}

    public static boolean matches(String redirectUri) {
        if (redirectUri == null || redirectUri.isBlank()) {
            return false;
        }
        final URI uri;
        try {
            uri = URI.create(redirectUri.trim());
        } catch (IllegalArgumentException ex) {
            return false;
        }
        String path = uri.getPath();
        if (path == null) {
            return false;
        }
        return path.endsWith("/api/login/callback") || path.endsWith("/api/desk/login/callback");
    }
}
