<#-- register-id face check: second stage of the login, after the UIN (Username Form). -->
<#import "template.ftl" as layout>
<@layout.registrationLayout displayMessage=true; section>
    <#if section = "header">
        Face check
    <#elseif section = "form">
        <p>ID number <strong>${faceUin}</strong>. Look at the camera and follow the steps.</p>
        <link rel="stylesheet" href="${faceStyle}">
        <div id="register-id-face"
             data-challenge-id="${faceChallengeId}"
             data-required-blinks="${faceRequiredBlinks}"
             data-model-url="${faceModels}">
            <p>Getting the face check ready…</p>
        </div>
        <form id="register-id-face-form" action="${url.loginAction}" method="post">
            <input type="hidden" name="faceResult" value="">
        </form>
        <noscript><p>The face check needs JavaScript. Turn it on and reload this page.</p></noscript>
        <script src="${faceScript}"></script>
    </#if>
</@layout.registrationLayout>
