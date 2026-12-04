package org.registerid.face;

import java.util.List;
import org.keycloak.Config;
import org.keycloak.authentication.Authenticator;
import org.keycloak.authentication.AuthenticatorFactory;
import org.keycloak.models.AuthenticationExecutionModel;
import org.keycloak.models.KeycloakSession;
import org.keycloak.models.KeycloakSessionFactory;
import org.keycloak.provider.ProviderConfigProperty;

public final class FaceLoginAuthenticatorFactory implements AuthenticatorFactory {
    public static final String ID = "register-id-face-login";
    private static final FaceLoginAuthenticator SINGLETON = new FaceLoginAuthenticator();

    @Override
    public Authenticator create(KeycloakSession session) {
        return SINGLETON;
    }

    @Override
    public String getId() {
        return ID;
    }

    @Override
    public String getDisplayType() {
        return "Register ID face login";
    }

    @Override
    public String getReferenceCategory() {
        return "password";
    }

    @Override
    public boolean isConfigurable() {
        return true;
    }

    @Override
    public AuthenticationExecutionModel.Requirement[] getRequirementChoices() {
        return new AuthenticationExecutionModel.Requirement[] {
            AuthenticationExecutionModel.Requirement.REQUIRED,
            AuthenticationExecutionModel.Requirement.ALTERNATIVE,
            AuthenticationExecutionModel.Requirement.DISABLED
        };
    }

    @Override
    public boolean isUserSetupAllowed() {
        return false;
    }

    @Override
    public String getHelpText() {
        return "Replaces the password with the register-id UIN and face check, for citizen and staff logins to register-id.";
    }

    @Override
    public List<ProviderConfigProperty> getConfigProperties() {
        return List.of(
            new ProviderConfigProperty(
                "appBase",
                "App base URL",
                "Browser origin of register-id, with no path. The face page opens here.",
                ProviderConfigProperty.STRING_TYPE,
                "http://localhost:8000"
            ),
            new ProviderConfigProperty(
                "appInternalBase",
                "App internal URL",
                "Address Keycloak uses to redeem the code, with no path, for example http://app:8000 or the in-cluster service. Empty uses the App base URL.",
                ProviderConfigProperty.STRING_TYPE,
                null
            ),
            new ProviderConfigProperty(
                "redeemSecret",
                "Redeem secret",
                "Same value as FACE_LOGIN_REDEEM_SECRET. Sent only to the app.",
                ProviderConfigProperty.PASSWORD,
                null
            )
        );
    }

    @Override
    public void init(Config.Scope config) {}

    @Override
    public void postInit(KeycloakSessionFactory factory) {}

    @Override
    public void close() {}
}
