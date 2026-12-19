from django.urls import path
from .views import chapter_reader, payment_page, story_detail, story_react, story_unlock

urlpatterns = [
    path("story/<slug:slug>/", story_detail, name="story_detail"),
    path("story/<slug:slug>/react/", story_react, name="story_react"),
    path("chapter/<int:id>/", chapter_reader, name="chapter_reader"),
    path("payment/<int:story_id>/", payment_page, name="payment_page"),
    path("story/<int:story_id>/fungua/", story_unlock, name="story_unlock"),
]
