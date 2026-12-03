package org.registerid.face;

import java.net.URI;

/** True only for the citizen OIDC callback, never the desk callback. */
public final class CitizenCallback {
    private CitizenCallback() {}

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
        if (path.contains("/api/desk/login/callback")) {
            return false;
        }
        return path.endsWith("/api/login/callback");
    }
}
