package org.registerid.face;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.Base64;
import javax.ws.rs.core.MultivaluedMap;
import javax.ws.rs.core.Response;
import org.keycloak.authentication.AuthenticationFlowContext;
import org.keycloak.authentication.AuthenticationFlowError;
import org.keycloak.authentication.Authenticator;
import org.keycloak.models.AuthenticatorConfigModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.RoleModel;
import org.keycloak.models.UserModel;

/**
 * Sends the browser to the register-id face page and redeems the posted code
 * with the app. The attempt redeemed is the note on this Keycloak session.
 * This class does not assign roles and does not change a password.
 */
public final class FaceLoginAuthenticator implements Authenticator {
    static final String ATTEMPT_NOTE = "register-id-face-attempt";
    private static final HttpClient HTTP = HttpClient.newBuilder()
        .connectTimeout(Duration.ofSeconds(3))
        .followRedirects(HttpClient.Redirect.NEVER)
        .build();

    @Override
    public void authenticate(AuthenticationFlowContext context) {
        String redirect = context.getAuthenticationSession().getRedirectUri();
        if (!CitizenCallback.matches(redirect)) {
            context.attempted();
            return;
        }
        String appBase = config(context, "appBase");
        if (appBase.isBlank()) {
            deny(context);
            return;
        }
        String attempt = context.getAuthenticationSession().getAuthNote(ATTEMPT_NOTE);
        if (attempt == null || attempt.isBlank()) {
            byte[] bytes = new byte[32];
            new SecureRandom().nextBytes(bytes);
            attempt = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
            context.getAuthenticationSession().setAuthNote(ATTEMPT_NOTE, attempt);
        }
        String action = context.getActionUrl(context.generateAccessCode()).toString();
        String target = trimSlash(appBase)
            + "/login/face?attempt=" + url(attempt)
            + "&return=" + url(action);
        Response response = Response.seeOther(URI.create(target)).build();
        context.forceChallenge(response);
    }

    @Override
    public void action(AuthenticationFlowContext context) {
        String attempt = context.getAuthenticationSession().getAuthNote(ATTEMPT_NOTE);
        MultivaluedMap<String, String> form = context.getHttpRequest().getDecodedFormParameters();
        String code = form.getFirst("loginCode");
        String uin = form.getFirst("uin");
        if (attempt == null || attempt.isBlank() || code == null || code.isBlank() || uin == null || uin.isBlank()) {
            deny(context);
            return;
        }
        String username = redeem(context, code, attempt, uin.trim());
        if (username == null || username.isBlank()) {
            deny(context);
            return;
        }
        UserModel user = context.getSession().users().getUserByUsername(context.getRealm(), username);
        if (user == null || !user.isEnabled() || !username.equals(uin.trim()) || staff(user)) {
            deny(context);
            return;
        }
        context.setUser(user);
        context.success();
    }

    private static String redeem(AuthenticationFlowContext context, String code, String attempt, String uin) {
        String appBase = redeemBase(context);
        String secret = config(context, "redeemSecret");
        if (appBase.isBlank() || secret.isBlank()) {
            return null;
        }
        String body = "{\"code\":" + json(code) + ",\"attempt\":" + json(attempt) + ",\"uin\":" + json(uin) + "}";
        HttpRequest request = HttpRequest.newBuilder(URI.create(trimSlash(appBase) + "/api/login/code/redeem"))
            .timeout(Duration.ofSeconds(5))
            .header("Content-Type", "application/json")
            .header("X-Register-Id-Face-Login", secret)
            .POST(HttpRequest.BodyPublishers.ofString(body))
            .build();
        try {
            HttpResponse<String> response = HTTP.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200) {
                return null;
            }
            return username(response.body());
        } catch (Exception ex) {
            return null;
        }
    }

    static String username(String body) {
        if (body == null) {
            return null;
        }
        String marker = "\"username\"";
        int key = body.indexOf(marker);
        if (key < 0) {
            return null;
        }
        int colon = body.indexOf(':', key + marker.length());
        if (colon < 0) {
            return null;
        }
        int open = body.indexOf('"', colon + 1);
        int close = open < 0 ? -1 : body.indexOf('"', open + 1);
        if (open < 0 || close < 0) {
            return null;
        }
        return body.substring(open + 1, close);
    }

    private static boolean staff(UserModel user) {
        return user.getRealmRoleMappingsStream()
            .map(RoleModel::getName)
            .anyMatch(name -> "officer".equals(name) || "admin".equals(name));
    }

    private static void deny(AuthenticationFlowContext context) {
        Response page = context.form().setError("Face login was not accepted.").createErrorPage(Response.Status.UNAUTHORIZED);
        context.failureChallenge(AuthenticationFlowError.INVALID_CREDENTIALS, page);
    }

    /** Keycloak calls the app server to server. Inside a container, the browser origin is often not reachable. */
    private static String redeemBase(AuthenticationFlowContext context) {
        return redeemBase(config(context, "appInternalBase"), config(context, "appBase"));
    }

    static String redeemBase(String internal, String browser) {
        return internal == null || internal.isBlank() ? browser : internal;
    }

    private static String config(AuthenticationFlowContext context, String name) {
        AuthenticatorConfigModel model = context.getAuthenticatorConfig();
        if (model == null || model.getConfig() == null) {
            return "";
        }
        String value = model.getConfig().get(name);
        return value == null ? "" : value.trim();
    }

    private static String trimSlash(String value) {
        return value.endsWith("/") ? value.substring(0, value.length() - 1) : value;
    }

    private static String url(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }

    private static String json(String value) {
        return "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
    }

    @Override
    public boolean requiresUser() {
        return false;
    }

    @Override
    public boolean configuredFor(KeycloakSession session, RealmModel realm, UserModel user) {
        return true;
    }

    @Override
    public void setRequiredActions(KeycloakSession session, RealmModel realm, UserModel user) {}

    @Override
    public void close() {}
}
