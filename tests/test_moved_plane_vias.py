#!/usr/bin/env python3
"""A signal pass may take a plane pad's via only when every pad that reached
the plane through it still does. Boards where the signal's one corridor runs through the via
and any other place for it leaves a pad off the plane: the via must stay, and
the signal stays open (what `preserve_plane_fanout` does always).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "plugins"), os.path.join(ROOT, "tests")]
import pcbnew  # noqa: E402

from autorouter.engine.compat import zone_filler  # noqa: E402
from autorouter.engine.native import extract, pipeline  # noqa: E402
from autorouter.engine.native.problem import NativeOptions  # noqa: E402
from test_plane_foreign_pour import zone  # noqa: E402
from test_shove_scope import add_pad, add_via, outline  # noqa: E402

BOARD = ((1, 1), (39, 1), (39, 29), (1, 29))


def new_board(*names):
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    outline(board, 40, 30)
    nets = []
    for name in names:
        net = pcbnew.NETINFO_ITEM(board, name)
        board.Add(net)
        nets.append(net)
    return board, nets


def part(board, ref, *pads):
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference(ref)
    board.Add(fp)
    for pad in pads:
        add_pad(fp, *pad)
    return fp


def fill(board):
    zone_filler(board).Fill(board.Zones())
    board.BuildConnectivity()


def area(*mm):
    return [int(v * 1_000_000) for v in mm]


def split_plane():
    """+3V3 on In2 with a +12V area over it round the pad at (20, 15): the
    early pass runs a 5 mm track to a via west of the area, across the only
    F.Cu corridor SIG has. A via by the pad would land in the +12V."""
    board, (v3, v12, sig) = new_board("+3V3", "+12V", "SIG")
    part(board, "J1", (1, 5, 15, v3), (3, 30, 26, v12))
    add_via(board, v3, 5, 15)
    add_via(board, v12, 23, 21)
    for ref, x, y, net in (("TP0", 20, 15, v3), ("TP1", 18, 5, sig), ("TP2", 18, 25, sig)):
        part(board, ref, (1, x, y, net))
    zone(board, v3, pcbnew.In2_Cu, BOARD, 0)
    zone(board, v12, pcbnew.In2_Cu, ((16, 8), (24, 8), (24, 22), (16, 22)), 1)
    walls = [area(0, 14.6, 14.9, 15.4), area(20.7, 0, 21.6, 30), area(10, 0, 21.6, 4.3), area(10, 25.7, 21.6, 30)]
    frame = [area(15.6, 3, 18.6, 27), area(22, 3, 25, 27), area(15.6, 3, 25, 12.5), area(15.6, 17.5, 25, 27)]
    return board, "+3V3", dict(
        keepouts=walls, layer_keepouts=[dict(rect_nm=r, layers=["In1.Cu", "In2.Cu", "B.Cu"]) for r in frame])


def exposed_pad():
    """An exposed pad with room for one via, and a GND pin tied to its edge:
    the pin reaches the plane through the pad, so it is no way out for it."""
    board, (gnd, sig) = new_board("GND", "SIG")
    none = board.FindNet(0)
    u1 = part(board, "U1", (9, 20, 15, gnd, 2.4, 2.4))
    for k, y in enumerate((14.5, 15, 15.5)):
        add_pad(u1, k + 1, 22.4, y, gnd if y == 15 else none, 0.7, 0.25)
        add_pad(u1, k + 4, 17.6, y, none, 0.7, 0.25)
    for ref, y in (("TP0", 5), ("TP1", 25)):
        pad = next(iter(part(board, ref, (1, 19.4, y, sig)).Pads()))
        back = pcbnew.LSET()
        back.AddLayer(pcbnew.B_Cu)
        back.AddLayer(pcbnew.B_Mask)
        pad.SetLayerSet(back)
    part(board, "C1", (1, 5, 15, gnd))
    add_via(board, gnd, 5, 15)
    zone(board, gnd, pcbnew.In2_Cu, BOARD, 0)
    return board, "GND", dict(
        layer_keepouts=[dict(rect_nm=r, layers=["B.Cu"]) for r in (area(0, 13, 18.85, 17), area(19.95, 13, 40, 17))],
        via_keepouts=[dict(rect_nm=r, nets=["GND"]) for r in (
            area(0, 0, 40, 13.75), area(0, 15, 40, 30), area(0, 0, 18.75, 30), area(20, 0, 40, 30))])


def no_vias(board, *rects):
    """Rule areas on all four layers, in mm."""
    for x0, y0, x1, y1 in rects:
        rule = pcbnew.ZONE(board)
        rule.SetIsRuleArea(True)
        rule.SetDoNotAllowVias(True)
        for what in ("ZoneFills", "CopperPour", "Tracks", "Pads", "Footprints"):
            if hasattr(rule, "SetDoNotAllow" + what):
                getattr(rule, "SetDoNotAllow" + what)(False)
        layers = pcbnew.LSET()
        for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
            layers.AddLayer(layer)
        rule.SetLayerSet(layers)
        rule.Outline().NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            rule.Outline().Append(int(x * 1_000_000), int(y * 1_000_000))
        board.Add(rule)


def two_spots(spots, walls):
    """GND on In2 with a +12V area over its right part, a GND pad C1 with
    room for a via in x a..b (where SIG has to pass on B.Cu) and c..d."""
    board, (gnd, v12, sig) = new_board("GND", "+12V", "SIG")
    part(board, "J1", (1, 5, 15, gnd), (3, 34, 26, v12))
    add_via(board, gnd, 5, 15)
    add_via(board, v12, 34, 24)
    part(board, "C1", (1, 20, 15, gnd))
    for ref, y in (("TP0", 5), ("TP1", 25)):
        back = pcbnew.LSET()
        back.AddLayer(pcbnew.B_Cu)
        back.AddLayer(pcbnew.B_Mask)
        next(iter(part(board, ref, (1, 20, y, sig)).Pads())).SetLayerSet(back)
    zone(board, gnd, pcbnew.In2_Cu, BOARD, 0)
    zone(board, v12, pcbnew.In2_Cu, ((21.6, 2), (38, 2), (38, 28), (21.6, 28)), 1)
    a, b, c, d = spots
    no_vias(board, (0, 0, 40, 13.2), (0, 14.7, 40, 30), (0, 0, a, 30), (b, 0, c, 30), (d, 0, 40, 30))
    return board, gnd, [dict(rect_nm=area(*w), layers=["B.Cu"]) for w in walls]


def loose_patch():
    """The other spot is on a GND patch on B.Cu that nothing joins to the
    plane."""
    board, gnd, walls = two_spots((19.5, 20.5, 22.6, 24.2),
                                  ((0, 12, 19.45, 17), (20.55, 12, 21, 17), (20.55, 12, 40, 12.6)))
    zone(board, gnd, pcbnew.B_Cu, ((21.8, 12), (26, 12), (26, 18), (21.8, 18)), 0)
    return board, "GND", dict(layer_keepouts=walls, routable_layers=[True, False, False, True])


LEG = ((19.3, 8), (20.7, 8), (20.7, 14.35), (19.3, 14.35))      # holds C1's via, not the other spot


def hangs_on(*pours, cut=False):
    """C2, over the +12V area, reaches the plane through F.Cu pours and the
    via of C1. The other spot serves C1 but is outside those pours."""
    board, gnd, walls = two_spots((17, 18.4, 19.5, 20.5),
                                  ((20.55, 12, 40, 17), (18.7, 12, 19.45, 17), (0, 12, 19.45, 12.6)))
    part(board, "C2", (1, 31, 9, gnd))
    for priority, points in enumerate(pours):
        pour = zone(board, gnd, pcbnew.F_Cu, points, priority)
        pour.SetLocalClearance(250_000)
        pour.SetMinThickness(200_000)
    if cut:
        user = pcbnew.NETINFO_ITEM(board, "USER")
        board.Add(user)
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(pcbnew.VECTOR2I(12_000_000, 6_000_000))
        track.SetEnd(pcbnew.VECTOR2I(12_000_000, 11_500_000))
        track.SetWidth(200_000)
        track.SetLayer(pcbnew.F_Cu)
        track.SetNet(user)
        track.SetLocked(True)
        board.Add(track)
    return board, "GND", dict(layer_keepouts=walls)


def hangs_on_the_pour():
    return hangs_on(((19.3, 8), (32, 8), (32, 10), (20.7, 10), (20.7, 14.35), (19.3, 14.35)))


def hangs_on_a_narrow_neck():
    return hangs_on(((19.3, 8.6), (32, 8.6), (32, 9.4), (20.7, 9.4), (20.7, 14.35), (19.3, 14.35)))


def hangs_on_two_zones():
    return hangs_on(LEG, ((19.3, 8), (32, 8), (32, 10), (19.3, 10)))


def hangs_on_a_cut_pour():
    """The pour also reaches J1's via, but a user's track cuts it on the way."""
    return hangs_on(((4, 8), (32, 8), (32, 10), (20.7, 10), (20.7, 14.35), (19.3, 14.35), (19.3, 10), (6, 10),
                     (6, 16), (4, 16)), cut=True)


def free_to_move():
    """The same corridor with nothing on the pour: the via moves over and SIG
    gets through."""
    board, _, walls = two_spots((17, 18.4, 19.5, 20.5),
                                ((20.55, 12, 40, 17), (18.7, 12, 19.45, 17), (0, 12, 19.45, 12.6)))
    return board, "GND", dict(layer_keepouts=walls)


def fills(board):
    return [(z.IsFilled(), z.NeedRefill(), lid, z.GetFilledPolysList(lid).Format())
            for z in board.Zones() if not z.GetIsRuleArea()
            for lid in z.GetLayerSet().CuStack() if z.HasFilledPolysForLayer(lid)]


def check_fills_kept():
    """The refill that decides which vias are held is not left on the board."""
    ok = True
    for filled in (True, False):
        board, plane, _ = hangs_on_the_pour()
        if filled:
            fill(board)
            add_via(board, board.FindNet("+12V"), 12, 9)      # the fill on the board is out of date now
        gnd = board.FindNet(plane)
        add_via(board, gnd, 20, 14.1)
        job = [t for t in board.GetTracks() if t.GetPosition().x == 20_000_000]
        before = fills(board)
        layers = extract.copper_layers(board, NativeOptions())
        extract.mark_plane_layers(board, layers)
        found = extract.plane_holds(board, {gnd.GetNetCode(): job}, layers)[gnd.GetNetCode()]
        ok &= fills(board) == before and len(found["held"]) == 1 and before[0][0] == filled
    return ok


def check_two_layer_plane():
    """GND poured on both sides of a two-layer board, joined by a via: another
    via reaches the plane also where only the smaller pour lies under it."""
    board, (gnd, v12) = new_board("GND", "+12V")
    board.SetCopperLayerCount(2)
    part(board, "C1", (1, 10, 15, gnd))
    part(board, "C2", (1, 30, 15, gnd))
    zone(board, gnd, pcbnew.F_Cu, BOARD, 0)
    zone(board, gnd, pcbnew.B_Cu, BOARD, 0)
    zone(board, v12, pcbnew.B_Cu, ((24, 8), (36, 8), (36, 22), (24, 22)), 1)
    part(board, "J1", (1, 34, 20, v12))
    add_via(board, v12, 34, 18)
    add_via(board, gnd, 10, 17)
    add_via(board, gnd, 30, 17)
    vias = [t for t in board.GetTracks() if t.GetNetname() == "GND"]
    layers = extract.copper_layers(board, NativeOptions())
    extract.mark_plane_layers(board, layers)
    found = extract.plane_holds(board, {gnd.GetNetCode(): vias}, layers)[gnd.GetNetCode()]
    return len(found["meets"]) == 2 and not found["held"]


def main():
    failures = 0
    for name, check in (("the board keeps its own fills", check_fills_kept),
                        ("either side of a two-layer pour is the plane", check_two_layer_plane)):
        ok = check()
        print("ok  " if ok else "FAIL", name)
        failures += not ok
    for make in (split_plane, exposed_pad, loose_patch, hangs_on_the_pour, hangs_on_a_narrow_neck, hangs_on_two_zones,
                 hangs_on_a_cut_pour, free_to_move):
        board, plane, scene = make()
        fill(board)
        out = pipeline.run_job(board, NativeOptions(
            stitch_vias=False, pitch_mm=0.1, allow_vias=False, time_limit_s=120, **scene), escalate=False)
        fill(board)
        apart = board.GetConnectivity().GetUnconnectedCount(True)
        why = [d.get("candidate_rejected") for d in out.failed_detail]
        # the reason shows the signal did ask for the via's place (one that
        # another pad hangs on is held from the start and never asked for)
        reason = None if make.__name__.startswith("hangs_on") else "plane_pad_would_lose_its_via"
        ok = plane not in out.failed and apart == 1 and why == [reason]
        if make is free_to_move:
            ok = not out.failed and apart == 0
        print(f"{'ok  ' if ok else 'FAIL'} {make.__name__}: failed {out.failed}, unconnected {apart}, {why}")
        failures += not ok
    print("test_moved_plane_vias:", "FAILED" if failures else "all passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
