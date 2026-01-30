from allauth.socialaccount.providers.facebook.views import (
    FacebookOAuth2Adapter
)

class FacebookOAuth2AdapterPage(FacebookOAuth2Adapter):
    def get_login_url(self, request, **kwargs):
        url = super().get_login_url(request, **kwargs)
        if "display=" not in url:
            separator = "&" if "?" in url else "?"
            url += f"{separator}display=page"
        return url
