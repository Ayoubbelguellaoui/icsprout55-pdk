import argparse
import sys

try:
    import pya
except ImportError:
    import klayout.db as pya


def make_ring(dbu, x0, y0, x1, y1, outer, inner):
    o = pya.Region(pya.Box(
        round((x0 + outer) / dbu),
        round((y0 + outer) / dbu),
        round((x1 - outer) / dbu),
        round((y1 - outer) / dbu),
    ))
    i = pya.Region(pya.Box(
        round((x0 + inner) / dbu),
        round((y0 + inner) / dbu),
        round((x1 - inner) / dbu),
        round((y1 - inner) / dbu),
    ))
    return o - i


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--die-width", type=float, required=True)
    parser.add_argument("--die-height", type=float, required=True)
    parser.add_argument("--top-cell", default=None)
    args = parser.parse_args()

    ly = pya.Layout()
    ly.read(args.input)
    top = ly.cell(args.top_cell) if args.top_cell else ly.top_cell()
    if top is None:
        sys.exit(f"Top cell '{args.top_cell}' not found in {args.input}")
    dbu = ly.dbu

    w = args.die_width
    h = args.die_height
    if w <= 50.0 or h <= 50.0:
        sys.exit(1)

    sr = ly.create_cell("ics55_sealring")

    def insert_ring(layer, dt, outer, inner):
        li = ly.layer(layer, dt)
        sr.shapes(li).insert(make_ring(dbu, 0.0, 0.0, w, h, outer, inner))

    insert_ring(354, 13, 0.0, 24.0)
    for lyr in (2, 41, 81, 82, 83, 84, 85, 103):
        insert_ring(lyr, 3, 0.0, 24.0)

    insert_ring(53, 1, 2.5, 21.5)
    insert_ring(2, 1, 3.0, 21.0)

    for outer, inner in ((3.0, 10.0), (14.0, 21.0)):
        for lyr in (81, 82, 83, 84, 85, 103):
            insert_ring(lyr, 1, outer, inner)
        for vlyr in (72, 91, 92, 93, 94, 113):
            insert_ring(vlyr, 1, outer + 1.5, outer + 2.5)
            insert_ring(vlyr, 1, inner - 2.5, inner - 1.5)

    top.insert(pya.CellInstArray(sr.cell_index(), pya.Trans(0, 0)))

    opts = pya.SaveLayoutOptions()
    opts.write_context_info = False
    ly.write(args.output, opts)


if __name__ == "__main__":
    main()
