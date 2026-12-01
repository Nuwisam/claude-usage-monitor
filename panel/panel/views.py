"""Which renderer draws what, where.

Two questions that used to be one. A LIVE frame is chosen by what the screen shows and
how big it is; a CARD (a supervisor's, a configuration error) by size alone. They differ
because a card is drawn exactly when panel.json cannot be trusted: run.pyw lets nothing
out of that file but the device and its mounting, so it does not know the view — and it
does not need to, since a canvas no view but one draws has only one card to give.
"""
from . import layout_tiles, render, tiles
from .config import BANDS, SESSIONS

TILE_CANVAS = (layout_tiles.WIDTH, layout_tiles.HEIGHT)


def canvases(view):
    """The canvases this build draws a view on, sorted."""
    return [TILE_CANVAS] if view == SESSIONS else sorted(render.LAYOUTS)


def renderer_for(view, canvas, glue_pair=True):
    """The renderer of live frames. ValueError for a pair nothing draws."""
    if view == SESSIONS:
        return tiles.TilesRenderer(*canvas)
    return render.Renderer(*canvas, glue_pair=glue_pair)


def card(canvas, lines):
    """A full-screen message as a Frame, for any canvas this build knows."""
    if tuple(canvas) == TILE_CANVAS:
        return tiles.TilesRenderer(*canvas).card(lines)
    return render.Renderer(*canvas).frame(render.ScreenState(message=lines))


__all__ = ["BANDS", "SESSIONS", "TILE_CANVAS", "canvases", "renderer_for", "card"]
