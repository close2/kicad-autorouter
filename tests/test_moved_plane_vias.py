#!/usr/bin/env python3
"""A signal pass may take a plane pad's via only when the pad reaches its
plane again. Two boards where the signal's one corridor runs through the via
and every other way out for the pad leads off the plane: the via must stay,
and the signal stays open (what `preserve_plane_fanout` does always).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "plugins"), os.path.join(ROOT, "tests")]
import pcbnew  # noqa: E402

from autorouter.engine.compat import zone_filler  # noqa: E402
from autorouter.engine.native import pipeline  # noqa: E402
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


def main():
    failures = 0
    for make in (split_plane, exposed_pad):
        board, plane, scene = make()
        fill(board)
        out = pipeline.run_job(board, NativeOptions(
            stitch_vias=False, pitch_mm=0.1, allow_vias=False, time_limit_s=120, **scene), escalate=False)
        fill(board)
        apart = board.GetConnectivity().GetUnconnectedCount(True)
        why = [d.get("candidate_rejected") for d in out.failed_detail]
        # the reason shows the signal did ask for the via's place
        ok = plane not in out.failed and apart == 1 and why == ["plane_pad_would_lose_its_via"]
        print(f"{'ok  ' if ok else 'FAIL'} {make.__name__}: failed {out.failed}, unconnected {apart}, {why}")
        failures += not ok
    print("test_moved_plane_vias:", "FAILED" if failures else "all passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
