from django.shortcuts import render

from .records import (
    MODO_LABELS,
    MODOS,
    RITMOS,
    biggest_upsets,
    fastest_mates,
    filtered_games,
    highest_rated_games,
    longest_games,
    ritmo_label,
)


def records(request):
    ritmo = request.GET.get("ritmo", "todos")
    if ritmo not in RITMOS:
        ritmo = "todos"
    modo = request.GET.get("modo", "todos")
    if modo not in MODOS:
        modo = "todos"

    games = filtered_games(ritmo, modo)
    sections = [
        {
            "title": "Xeque-mates mais rápidos",
            "hint": "Partidas que acabaram em xeque-mate, das mais curtas para as mais longas.",
            "rows": fastest_mates(games),
        },
        {
            "title": "Partidas mais longas",
            "hint": "As partidas com mais lances.",
            "rows": longest_games(games),
        },
        {
            "title": "Maiores surpresas",
            "hint": "Vitórias de quem tinha menos rating, pela diferença para o adversário.",
            "rows": biggest_upsets(games),
        },
        {
            "title": "Ratings mais altos",
            "hint": "As partidas em que os dois jogadores tinham os ratings mais altos.",
            "rows": highest_rated_games(games),
        },
    ]
    context = {
        "ritmo": ritmo,
        "modo": modo,
        "ritmo_chips": [(key, ritmo_label(key), f"?ritmo={key}&modo={modo}") for key in RITMOS],
        "modo_chips": [(key, MODO_LABELS[key], f"?ritmo={ritmo}&modo={key}") for key in MODOS],
        "total": games.count(),
        "uncounted": games.filter(plies__isnull=True).exclude(pgn="").count(),
        "sections": sections,
    }
    return render(request, "web/records.html", context)
