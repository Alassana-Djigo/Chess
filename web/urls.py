from django.urls import path

from . import game_views, records_views, versus_views, views

urlpatterns = [
    path("", views.home, name="home"),
    path("players/", views.player_search, name="player_search"),
    path("todos-os-tempos/", views.historic, name="historic_players"),
    path("players/<int:pk>/", views.player_detail, name="player_detail"),
    path("partidas/<int:pk>/", game_views.game_detail, name="game_detail"),
    path("recordes/", records_views.records, name="records"),
    path("confronto/", versus_views.versus_form, name="versus_form"),
    path("confronto/<int:a>/<int:b>/", versus_views.versus, name="versus"),
]
