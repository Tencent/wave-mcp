"""Static driver and fan-in queries for built-in Verilog gates."""
from wave_mcp.netlist.slang_netlist import build_netlist
from wave_mcp.sources.rtl_source import RtlSource


def test_gate_drivers_and_fanin(tmp_path):
    source = tmp_path / "cone.sv"
    source.write_text("""module cone(input wire a, b, force_low, output wire prim_y, x, y);
  wire inner, floating;
  and u_and(inner, a, b);
  nor u_nor(prim_y, inner, force_low);
  buf (x, y, a);
endmodule
""")
    maps = str(tmp_path / "maps.json")
    build_netlist([str(source)], top="cone", out_path=maps)
    rtl = RtlSource(maps_path=maps)

    for name, line, inputs in [
        ("inner", 3, ["cone.a", "cone.b"]),
        ("prim_y", 4, ["cone.force_low", "cone.inner"]),
        ("x", 5, ["cone.a"]),
        ("y", 5, ["cone.a"]),
    ]:
        path = "cone." + name
        driver, = rtl.drivers(path)["drivers"]
        assert driver["line"] == line
        assert driver["rhs"] == inputs
        assert rtl.fan_in(path)["fan_in"] == inputs

    assert rtl.loads("cone.inner")["loads"] == ["cone.prim_y"]
    assert rtl.drivers("cone.floating")["reason"] == "undriven_signal"
    assert rtl.fan_in("cone.floating")["reason"] == "undriven_signal"
