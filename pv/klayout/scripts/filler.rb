require 'etc'

$stdout.sync = true

ly = RBA::Layout.new
ly.read($input)
top_name = $topcell || $top_cell
top = top_name ? ly.cell(top_name) : ly.top_cell
raise "Top cell '#{top_name}' not found in #{$input}" unless top
dbu = ly.dbu
m2d = RBA::CplxTrans.new(dbu).inverted
chip = top.dbbox
threads = $threads ? $threads.to_i : Etc.nprocessors

l_act       = ly.layer(2, 1)
l_act_dm    = ly.layer(2, 2)
l_act_blk   = ly.layer(2, 3)
l_nw        = ly.layer(9, 1)
l_poly      = ly.layer(41, 1)
l_poly_dm   = ly.layer(41, 2)
l_poly_blk  = ly.layer(41, 3)
l_m1        = ly.layer(81, 1)
l_m1_dm     = ly.layer(81, 2)
l_m1_blk    = ly.layer(81, 3)
l_m2        = ly.layer(82, 1)
l_m2_dm     = ly.layer(82, 2)
l_m2_blk    = ly.layer(82, 3)
l_m3        = ly.layer(83, 1)
l_m3_dm     = ly.layer(83, 2)
l_m3_blk    = ly.layer(83, 3)
l_m4        = ly.layer(84, 1)
l_m4_dm     = ly.layer(84, 2)
l_m4_blk    = ly.layer(84, 3)
l_m5        = ly.layer(85, 1)
l_m5_dm     = ly.layer(85, 2)
l_m5_blk    = ly.layer(85, 3)
l_t4m2      = ly.layer(103, 1)
l_t4m2_dm   = ly.layer(103, 2)
l_t4m2_blk  = ly.layer(103, 3)
l_indall    = ly.layer(302, 12)
l_grblk     = ly.layer(353, 12)
l_sringblk  = ly.layer(354, 13)
l_nodrc     = ly.layer(357, 12)

class FillReceiver < RBA::TileOutputReceiver
  def initialize(fill_cell, pat_idx, fc_box, rstep, cstep, origin)
    @fill_cell = fill_cell
    @pat_idx = pat_idx
    @fc_box = fc_box
    @rstep = rstep
    @cstep = cstep
    @origin = origin
  end
  def put(ix, iy, tile, obj, dbu, clip)
    @fill_cell.fill_region(obj, @pat_idx, @fc_box, @rstep, @cstep, @origin)
  end
end

def run_tiled_fill(ly, top, chip, dbu, m2d, threads, name, dm_layer, tile_w, pitch, stagger, origin_xy, inputs, expr)
  pat = ly.create_cell("#{name}_PAT")
  half = tile_w / 2.0
  pat.shapes(dm_layer).insert(m2d * RBA::DBox.new(-half, -half, half, half))
  holder = ly.create_cell("#{name}_FILL")
  ly.start_changes
  top.insert(RBA::CellInstArray.new(holder.cell_index, RBA::Trans.new(0, 0)))
  ly.end_changes

  fc_box = m2d * RBA::DBox.new(-half, -half, half, half)
  rstep  = m2d * RBA::DVector.new(pitch, stagger)
  cstep  = m2d * RBA::DVector.new(stagger, pitch)
  origin = m2d * RBA::DPoint.new(origin_xy[0], origin_xy[1])

  tp = RBA::TilingProcessor.new
  tp.frame = chip
  tp.dbu = dbu
  tp.threads = threads
  tp.tile_size(250.0, 250.0)
  tp.tile_border(20.0, 20.0)
  inputs.each { |k, lyr| tp.input(k, ly, top.cell_index, lyr) }
  tp.output("out", FillReceiver.new(holder, pat.cell_index, fc_box, rstep, cstep, origin))
  tp.queue(expr)
  begin
    ly.start_changes
    tp.execute("#{name} fill")
  ensure
    ly.end_changes
  end
end

common_blk = {
  "indall" => l_indall,
  "grblk" => l_grblk,
  "sringblk" => l_sringblk,
  "nodrc" => l_nodrc
}

edge_m = (3.0 / dbu).round

run_tiled_fill(
  ly, top, chip, dbu, m2d, threads,
  "ACT_DM", l_act_dm, 1.4, 2.2, 0.0, [0.5, 0.5],
  common_blk.merge("act" => l_act, "act_dm" => l_act_dm, "act_blk" => l_act_blk, "poly" => l_poly, "nw" => l_nw),
  "var m = _frame - _frame.sized(-#{edge_m});
   var nw_edge = nw.sized(#{(0.8 / dbu).round}) - nw.sized(-#{(0.8 / dbu).round});
   var r = (_tile & _frame) - m - act.sized(#{(0.8 / dbu).round}) - act_dm.sized(#{(0.8 / dbu).round}) - act_blk.sized(#{(1.0 / dbu).round}) - poly.sized(#{(0.8 / dbu).round}) - nw_edge - sringblk - grblk - indall - nodrc;
   _output(out, r)"
)

run_tiled_fill(
  ly, top, chip, dbu, m2d, threads,
  "POLY_DM", l_poly_dm, 1.15, 1.95, 0.0, [0.4, 0.4],
  common_blk.merge("poly" => l_poly, "poly_dm" => l_poly_dm, "poly_blk" => l_poly_blk, "act" => l_act),
  "var m = _frame - _frame.sized(-#{edge_m});
   var r = (_tile & _frame) - m - poly.sized(#{(0.6 / dbu).round}) - poly_dm.sized(#{(0.6 / dbu).round}) - poly_blk.sized(#{(1.0 / dbu).round}) - act.sized(#{(0.6 / dbu).round}) - sringblk - grblk - indall - nodrc;
   _output(out, r)"
)

[
  ["M1_DM", l_m1, l_m1_dm, l_m1_blk, 1.5, 2.5, 0.4, 0.8, [0.3, 0.3]],
  ["M2_DM", l_m2, l_m2_dm, l_m2_blk, 1.5, 2.5, 0.4, 0.8, [0.9, 0.9]],
  ["M3_DM", l_m3, l_m3_dm, l_m3_blk, 1.5, 2.5, 0.4, 0.8, [1.5, 1.5]],
  ["M4_DM", l_m4, l_m4_dm, l_m4_blk, 1.5, 2.5, 0.4, 0.8, [0.6, 1.2]],
  ["M5_DM", l_m5, l_m5_dm, l_m5_blk, 1.5, 2.5, 0.4, 0.8, [1.2, 0.6]],
  ["T4M2_DM", l_t4m2, l_t4m2_dm, l_t4m2_blk, 3.0, 4.8, 0.8, 1.5, [1.0, 1.0]]
].each do |name, drw, dm, blk, tw, pitch, stag, sp, orig|
  sp_dbu = (sp / dbu).round
  blk_dbu = (1.0 / dbu).round
  run_tiled_fill(
    ly, top, chip, dbu, m2d, threads,
    name, dm, tw, pitch, stag, orig,
    common_blk.merge("drw" => drw, "dm" => dm, "blk" => blk),
    "var m = _frame - _frame.sized(-#{edge_m});
     var r = (_tile & _frame) - m - drw.sized(#{sp_dbu}) - dm.sized(#{sp_dbu}) - blk.sized(#{blk_dbu}) - sringblk - grblk - indall - nodrc;
     _output(out, r)"
  )
end

opts = RBA::SaveLayoutOptions.new
opts.write_context_info = false
ly.write($output, opts)
