package org.registerid.face;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import javax.ws.rs.core.MultivaluedMap;
import javax.ws.rs.core.Response;
import org.keycloak.authentication.AuthenticationFlowContext;
import org.keycloak.authentication.AuthenticationFlowError;
import org.keycloak.authentication.Authenticator;
import org.keycloak.forms.login.LoginFormsProvider;
import org.keycloak.models.AuthenticatorConfigModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.UserModel;
import org.keycloak.models.credential.PasswordCredentialModel;
import org.keycloak.util.JsonSerialization;

/**
 * Second stage of the login, next to Keycloak's Password Form as an ALTERNATIVE.
 * The first stage (Keycloak's Username Form) has already identified the user.
 * A user without a face skips this step (see isFaceUser) and gets the password;
 * a user with a face and a password can switch with "Try another way".
 *
 * <p>This stage shows the face check on the Keycloak login page. The camera
 * script and face models come from register-id. When the scan is done, the
 * page posts the result back here, and this class asks register-id, server to
 * server with the shared secret, whether the face matches the first-stage UIN.
 * The face is stored and compared by register-id and MOSIP ID Repo, never by
 * Keycloak.
 *
 * <p>This class does not assign roles and does not change a password.
 */
public final class FaceLoginAuthenticator implements Authenticator {
    static final String TEMPLATE = "register-id-face.ftl";
    static final String FACE_ATTRIBUTE = "face";
    static final String SECRET_HEADER = "X-Register-Id-Face-Login";
    static final String NOT_MATCHED = "The face did not match this ID.";
    static final String UNAVAILABLE = "Face login is not available right now. Try again later.";
    private static final int MAX_RESULT_LENGTH = 20_000;
    private static final HttpClient HTTP = HttpClient.newBuilder()
        .connectTimeout(Duration.ofSeconds(3))
        .followRedirects(HttpClient.Redirect.NEVER)
        .build();

    @Override
    public void authenticate(AuthenticationFlowContext context) {
        if (context.getUser() == null || config(context, "appBase").isBlank()) {
            // No first stage: the flow must ask for the UIN (Username Form) before this step.
            deny(context, UNAVAILABLE);
            return;
        }
        if (!isFaceUser(context.getSession(), context.getRealm(), context.getUser())) {
            // No face: let the Password Form, the other ALTERNATIVE, take over.
            context.attempted();
            return;
        }
        Response page = facePage(context, null);
        if (page == null) {
            deny(context, UNAVAILABLE);
            return;
        }
        context.challenge(page);
    }

    @Override
    public void action(AuthenticationFlowContext context) {
        UserModel expected = context.getUser();
        if (expected == null) {
            deny(context, UNAVAILABLE);
            return;
        }
        MultivaluedMap<String, String> form = context.getHttpRequest().getDecodedFormParameters();
        // The UIN always comes from the first stage, never from the browser.
        String uin = expected.getUsername();
        String body = checkBody(uin, form.getFirst("faceResult"));
        if (body == null) {
            retry(context, "The face check could not be read. Try again.");
            return;
        }
        Reply reply = check(context, body);
        // Officers and admins sign in the same way: they are citizens with a role.
        if (reply.accepted && sameUser(uin, reply.username) && expected.isEnabled()) {
            context.success();
            return;
        }
        retry(context, reply.message == null ? NOT_MATCHED : reply.message);
    }

    /** True only when register-id accepted the face for the user named in the first stage. */
    static boolean sameUser(String firstStage, String accepted) {
        return firstStage != null && !firstStage.isBlank() && firstStage.equals(accepted);
    }

    /**
     * The JSON sent to register-id: the first-stage UIN plus the probe and the
     * liveness report from the page. Any other field from the page is dropped,
     * so the page cannot choose the UIN. Null when the page result is unusable.
     */
    static String checkBody(String uin, String faceResult) {
        if (uin == null || uin.isBlank() || faceResult == null || faceResult.isBlank()
            || faceResult.length() > MAX_RESULT_LENGTH) {
            return null;
        }
        try {
            Object parsed = JsonSerialization.readValue(faceResult, Object.class);
            if (!(parsed instanceof Map)) {
                return null;
            }
            Map<?, ?> result = (Map<?, ?>) parsed;
            Object probe = result.get("probeDescriptor");
            Object liveness = result.get("liveness");
            if (!(probe instanceof List) || !(liveness instanceof Map)) {
                return null;
            }
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("uin", uin);
            body.put("probeDescriptor", probe);
            body.put("liveness", liveness);
            return JsonSerialization.writeValueAsString(body);
        } catch (Exception ex) {
            return null;
        }
    }

    /** register-id's answer. A 401 (wrong secret) has no message: the page shows the general one. */
    static Reply reply(int status, String body) {
        Map<?, ?> map = jsonObject(body);
        String message = status == 401 ? null : text(map.get("message"));
        if (status != 200) {
            return new Reply(false, null, message);
        }
        boolean accepted = Boolean.TRUE.equals(map.get("accepted"));
        return new Reply(accepted, accepted ? text(map.get("username")) : null, message);
    }

    private static Reply check(AuthenticationFlowContext context, String body) {
        String base = appInternalBase(context);
        String secret = config(context, "redeemSecret");
        if (base.isBlank() || secret.isBlank()) {
            return new Reply(false, null, UNAVAILABLE);
        }
        HttpRequest.Builder request = HttpRequest.newBuilder(URI.create(base + "/api/login/face/check"))
            .timeout(Duration.ofSeconds(15))
            .header("Content-Type", "application/json")
            .header(SECRET_HEADER, secret)
            .POST(HttpRequest.BodyPublishers.ofString(body));
        // register-id records who tried: the person's address and browser, not Keycloak's.
        String address = context.getConnection() == null ? null : context.getConnection().getRemoteAddr();
        if (address != null && !address.isBlank()) {
            request.header("X-Forwarded-For", address);
        }
        String agent = context.getHttpRequest().getHttpHeaders().getHeaderString("User-Agent");
        if (agent != null && !agent.isBlank()) {
            request.header("User-Agent", agent);
        }
        try {
            HttpResponse<String> response = HTTP.send(request.build(), HttpResponse.BodyHandlers.ofString());
            return reply(response.statusCode(), response.body());
        } catch (Exception ex) {
            return new Reply(false, null, UNAVAILABLE);
        }
    }

    /** The face page with a new single-use challenge from register-id, or null when register-id cannot be reached. */
    private static Response facePage(AuthenticationFlowContext context, String error) {
        Map<?, ?> challenge = newChallenge(context);
        String challengeId = challenge == null ? null : text(challenge.get("challengeId"));
        if (challengeId == null) {
            return null;
        }
        Object blinks = challenge.get("requiredBlinks");
        String appBase = trimSlash(config(context, "appBase"));
        LoginFormsProvider form = context.form()
            .setAttribute("faceUin", context.getUser().getUsername())
            .setAttribute("faceChallengeId", challengeId)
            .setAttribute("faceRequiredBlinks", blinks instanceof Number ? String.valueOf(((Number) blinks).intValue()) : "0")
            .setAttribute("faceScript", appBase + "/keycloak-face/register-id-face.js")
            .setAttribute("faceStyle", appBase + "/keycloak-face/register-id-face.css")
            .setAttribute("faceModels", appBase + "/models");
        if (error != null) {
            form.setError(error);
        }
        return form.createForm(TEMPLATE);
    }

    private static Map<?, ?> newChallenge(AuthenticationFlowContext context) {
        String base = appInternalBase(context);
        if (base.isBlank()) {
            return null;
        }
        HttpRequest request = HttpRequest.newBuilder(URI.create(base + "/api/face/challenge"))
            .timeout(Duration.ofSeconds(5))
            .header("Content-Type", "application/json")
            .POST(HttpRequest.BodyPublishers.ofString("{\"purpose\":\"check\"}"))
            .build();
        try {
            HttpResponse<String> response = HTTP.send(request, HttpResponse.BodyHandlers.ofString());
            return response.statusCode() == 200 ? jsonObject(response.body()) : null;
        } catch (Exception ex) {
            return null;
        }
    }

    private static void retry(AuthenticationFlowContext context, String message) {
        Response page = facePage(context, message);
        if (page == null) {
            deny(context, UNAVAILABLE);
            return;
        }
        context.failureChallenge(AuthenticationFlowError.INVALID_CREDENTIALS, page);
    }

    private static void deny(AuthenticationFlowContext context, String message) {
        Response page = context.form().setError(message).createErrorPage(Response.Status.UNAUTHORIZED);
        context.failureChallenge(AuthenticationFlowError.INVALID_CREDENTIALS, page);
    }

    /** Keycloak calls the app server to server. Inside a container, the browser origin is often not reachable. */
    private static String appInternalBase(AuthenticationFlowContext context) {
        return trimSlash(redeemBase(config(context, "appInternalBase"), config(context, "appBase")));
    }

    static String redeemBase(String internal, String browser) {
        return internal == null || internal.isBlank() ? browser : internal;
    }

    private static Map<?, ?> jsonObject(String body) {
        if (body == null || body.isBlank()) {
            return Map.of();
        }
        try {
            Object parsed = JsonSerialization.readValue(body, Object.class);
            return parsed instanceof Map ? (Map<?, ?>) parsed : Map.of();
        } catch (Exception ex) {
            return Map.of();
        }
    }

    private static String text(Object value) {
        return value instanceof String && !((String) value).isBlank() ? (String) value : null;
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
        return value != null && value.endsWith("/") ? value.substring(0, value.length() - 1) : value;
    }

    static final class Reply {
        final boolean accepted;
        final String username;
        final String message;

        Reply(boolean accepted, String username, String message) {
            this.accepted = accepted;
            this.username = username;
            this.message = message;
        }
    }

    @Override
    public boolean requiresUser() {
        return true;
    }

    /**
     * Always true. Keycloak 16 lists this step under "Try another way" without asking
     * configuredFor, and a false answer there ends in "credential setup required".
     * authenticate decides instead, with isFaceUser.
     */
    @Override
    public boolean configuredFor(KeycloakSession session, RealmModel realm, UserModel user) {
        return true;
    }

    /**
     * register-id sets the user attribute {@value #FACE_ATTRIBUTE} to "true" or "false".
     * A user without the attribute (made before it existed) counts as a face user
     * unless it has a password.
     */
    static boolean isFaceUser(KeycloakSession session, RealmModel realm, UserModel user) {
        boolean hasPassword = session.userCredentialManager().isConfiguredFor(realm, user, PasswordCredentialModel.TYPE);
        return hasFace(user.getFirstAttribute(FACE_ATTRIBUTE), hasPassword);
    }

    static boolean hasFace(String attribute, boolean hasPassword) {
        if (attribute == null || attribute.isBlank()) {
            return !hasPassword;
        }
        return "true".equalsIgnoreCase(attribute.trim());
    }

    @Override
    public void setRequiredActions(KeycloakSession session, RealmModel realm, UserModel user) {}

    @Override
    public void close() {}
}
