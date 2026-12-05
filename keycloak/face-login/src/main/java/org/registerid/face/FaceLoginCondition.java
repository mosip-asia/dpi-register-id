package org.registerid.face;

import org.keycloak.authentication.AuthenticationFlowContext;
import org.keycloak.authentication.authenticators.conditional.ConditionalAuthenticator;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.RealmModel;
import org.keycloak.models.UserModel;

/** Selects the face authenticator when this login returns to a register-id callback (citizen or staff). */
public final class FaceLoginCondition implements ConditionalAuthenticator {
    static final FaceLoginCondition SINGLETON = new FaceLoginCondition();

    @Override
    public boolean matchCondition(AuthenticationFlowContext context) {
        if (context == null || context.getAuthenticationSession() == null) {
            return false;
        }
        return AppCallback.matches(context.getAuthenticationSession().getRedirectUri());
    }

    @Override
    public void authenticate(AuthenticationFlowContext context) {
        // Conditional flows call matchCondition. A direct execution must not hang the browser.
        context.attempted();
    }

    @Override
    public void action(AuthenticationFlowContext context) {}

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
