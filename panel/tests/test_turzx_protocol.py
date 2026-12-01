"""TURZX 5.2" wire protocol, against a fake libusb.

Modelled on test_turing_protocol.py, with two deliberate departures from it.

FIRST: there is no `importorskip`. The rev A file skips when pyserial is missing because
what it guards is a transport for hardware nobody may have. Here the thing under test is
a CIPHER: if `pycryptodome` is absent this file must go RED, not print a quiet `s`. A
wrong packet on this link is not reported by anything — the firmware answers 0xC8 to a
frame it then fails to draw — so the encoder check is the only place the mistake can be
caught, and a skipped check is worse than no check because it reads as a pass.

SECOND: the cipher is checked against a KNOWN-ANSWER VECTOR written out below as a
literal, not against a second implementation. For rev A an independent encoder is three
lines of bit shifts and worth writing twice; for DES-CBC it would be the same library
called twice, which proves nothing.
"""
import io
import struct

import pytest
from PIL import Image

from panel.drivers import turzx_usb as t
from panel.drivers.base import DriverError
from panel.pixels import LITTLE, pack_rgb565

# The vector: a 500 B header for command 102, timestamp 0x01020304, payload size
# 0x00BEEF, zero-padded to 504 and sealed with key = IV = b"slv3tuzx". Produced once,
# on the bench, and pasted here — if this changes, the wire changed.
VECTOR_HEAD = bytes.fromhex("d508e75bad1759cb6d6d7ae2ca84094e")
VECTOR_TAIL = bytes.fromhex("a62c5113a6953877")


class FakeDll:
    """Enough of libusb-1.0 to run the driver with no hardware.

    `byref(x)._obj` is how the transferred-byte count is handed back, the same private
    detail the rev A driver reads out of pyserial. It is stable, and the alternative is
    not testing the transport at all.
    """

    def __init__(self, replies=()):
        self.writes = []
        self.replies = list(replies)
        self.reads = 0
        self.opened = 0
        self.claimed = 0
        self.released = 0
        self.closed = 0

    # -- the calls the driver makes ---------------------------------------

    def libusb_open(self, ptr, handle_ref):
        self.opened += 1
        handle_ref._obj.value = 0xBEEF
        return 0

    def libusb_claim_interface(self, h, iface):
        self.claimed += 1
        return 0

    def libusb_release_interface(self, h, iface):
        self.released += 1
        return 0

    def libusb_close(self, h):
        self.closed += 1
        return 0

    def libusb_strerror(self, code):
        return b"fake"

    def libusb_bulk_transfer(self, h, ep, data, length, n_ref, timeout):
        import ctypes as C
        n = n_ref._obj
        if ep == t.EP_OUT:
            self.writes.append(bytes(data[:length]))
            n.value = length
            return 0
        self.reads += 1
        if not self.replies:
            return -7                      # LIBUSB_ERROR_TIMEOUT
        reply = self.replies.pop(0)
        if reply is None:
            return -7
        C.memmove(data, reply, len(reply))
        n.value = len(reply)
        return 0


def ack_for(cmd, status=0xC8):
    """What the device sends back: the command echoed, then the status."""
    return bytes([cmd, status]) + bytes(510)


def driver(monkeypatch, replies=()):
    dll = FakeDll(replies)
    monkeypatch.setattr(t, "load", lambda dll_path=None: dll)
    found = t.Found(dll, ptr=1, bus=1, ports=(5,), address=13, pid=0x0050, index=0)
    return t.Turzx(found), dll


def opened(monkeypatch, replies=()):
    """A driver past open(), with the sync acknowledged and the log cleared.

    The leading `None` is not padding: `open()` drains the IN endpoint BEFORE it sends
    anything, so a queue that starts with a real reply would have it swallowed by the
    drain. That is the behaviour under test in
    `test_open_drains_whatever_the_previous_process_left`; here it just has to be fed
    an empty pipe, which is what a `None` (a timeout) means to the fake.
    """
    dev, dll = driver(monkeypatch, [None, ack_for(t.CMD_SYNC)] + list(replies))
    dev.open()
    dll.writes.clear()
    return dev, dll


# -- the packet --------------------------------------------------------------


def test_the_packet_is_512_bytes_with_the_trailer_where_the_firmware_looks():
    packet = t.sealed(t.header(t.CMD_SYNC))
    assert len(packet) == t.PACKET == 512
    assert packet[510] == 0xA1 and packet[511] == 0x1A
    # Six zero bytes between the ciphertext and the trailer. Stated in the header of
    # the driver because 504 + 2 does not reach 512 and the gap has to go somewhere.
    assert packet[504:510] == bytes(6)


def test_des_matches_the_known_vector():
    plain = bytearray(t.HEADER)
    plain[0] = t.CMD_UPLOAD_PNG
    plain[2] = 0x1A
    plain[3] = 0x6D
    plain[4:8] = struct.pack("<I", 0x01020304)
    plain[8:12] = struct.pack(">I", 0x00BEEF)
    packet = t.sealed(plain)
    assert packet[:16] == VECTOR_HEAD
    assert packet[496:504] == VECTOR_TAIL


def test_the_header_carries_the_payload_size_big_endian():
    head = t.header(t.CMD_UPLOAD_PNG, 0x00BEEF)
    assert head[0] == t.CMD_UPLOAD_PNG
    assert bytes(head[2:4]) == b"\x1a\x6d"
    assert bytes(head[8:12]) == struct.pack(">I", 0x00BEEF)


def test_only_the_three_measured_commands_exist():
    """The flash-equivalent opcodes must not be reachable from this module.

    11 restarts the device; 38/39/40 open, write and delete files in its storage; 125
    saves settings. None of them is needed to draw, and all of them are one typo away
    from bricking a panel — so the module must not name them at all.
    """
    commands = {v for k, v in vars(t).items()
                if k.startswith("CMD_") and isinstance(v, int)}
    assert commands == {t.CMD_SYNC, t.CMD_BRIGHTNESS, t.CMD_UPLOAD_PNG}
    assert commands.isdisjoint({11, 38, 39, 40, 125})


# -- the payload -------------------------------------------------------------


def test_rgb565_comes_back_as_the_pixels_that_went_in():
    """The whole reason this driver takes 565 instead of an image.

    Red must stay red: a raw mode with the channels the other way round would swap R
    and B and nothing downstream would notice.
    """
    src = Image.new("RGB", (4, 1))
    src.putdata([(255, 0, 0), (0, 255, 0), (0, 0, 255), (217, 119, 87)])
    packed = pack_rgb565(src, LITTLE)
    back = Image.frombytes("RGB", (4, 1), packed, "raw", "BGR;16")
    assert list(back.get_flattened_data()) == [
        (255, 0, 0), (0, 255, 0), (0, 0, 255),
        # ACCENT, quantised to 5/6/5 and expanded again — measured, not rounded by hand.
        (222, 117, 82),
    ]


def test_the_png_on_the_wire_is_rgba(monkeypatch):
    """Three channels are accepted and acknowledged, and draw ghosts. See the header."""
    dev, dll = opened(monkeypatch, [ack_for(t.CMD_UPLOAD_PNG)])
    dev.write(pack_rgb565(Image.new("RGB", t.NATIVE, (10, 20, 30)), LITTLE),
              (0, 0, *t.NATIVE))
    png = dll.writes[0][t.PACKET:]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert Image.open(io.BytesIO(png)).mode == "RGBA"


def test_the_frame_covers_the_glass_edge_to_edge(monkeypatch):
    """No letterbox and no scaling: the buffer this driver takes IS the glass, so the
    frame's own colour has to reach the corners."""
    dev, dll = opened(monkeypatch, [ack_for(t.CMD_UPLOAD_PNG)])
    dev.write(pack_rgb565(Image.new("RGB", t.NATIVE, (10, 20, 30)), LITTLE),
              (0, 0, *t.NATIVE))
    img = Image.open(io.BytesIO(dll.writes[0][t.PACKET:])).convert("RGB")
    assert img.size == t.NATIVE == (720, 1280)
    for xy in ((0, 0), (719, 0), (0, 1279), (719, 1279), (360, 640)):
        # 565 quantisation moves the value; what matters is that no black border is left.
        assert img.getpixel(xy) != (0, 0, 0)


def test_the_canvas_is_the_glass_turned_a_quarter(monkeypatch):
    """The client renders landscape and the host rotates. A canvas that did not match
    the glass turned would be caught by link.py, but only after the frame was drawn."""
    caps = t.caps_for()
    assert caps.native == (720, 1280)
    assert caps.canvas == (1280, 720)
    assert caps.rotate == 90


def test_a_buffer_of_the_wrong_size_is_refused_before_anything_goes_out(monkeypatch):
    dev, dll = opened(monkeypatch)
    with pytest.raises(Exception):
        dev.write(b"\x00" * 10, (0, 0, *t.NATIVE))
    assert dll.writes == []


# -- flow control ------------------------------------------------------------


def test_open_drains_whatever_the_previous_process_left(monkeypatch):
    """Without this every read answers the previous command. Measured twice."""
    stale = [ack_for(t.CMD_UPLOAD_PNG), ack_for(t.CMD_UPLOAD_PNG), None]
    dev, dll = driver(monkeypatch, stale + [ack_for(t.CMD_SYNC)])
    dev.open()
    # Two stale replies swallowed, the empty one ended the drain, then sync got its own.
    assert dll.reads >= 4
    assert dev.missed_ack == 0


def test_one_frame_takes_exactly_one_acknowledgement(monkeypatch):
    dev, dll = opened(monkeypatch, [ack_for(t.CMD_UPLOAD_PNG),
                                    ack_for(t.CMD_UPLOAD_PNG)])
    payload = pack_rgb565(Image.new("RGB", t.NATIVE, (1, 2, 3)), LITTLE)
    before = dll.reads
    assert dev.write(payload, (0, 0, *t.NATIVE)) == 0xC8
    assert dll.reads == before + 1
    assert dev.write(payload, (0, 0, *t.NATIVE)) == 0xC8
    assert dev.missed_ack == 0


def test_an_empty_packet_is_not_the_answer_and_is_read_past(monkeypatch):
    """The device sends a zero-length reply before the real one often enough that a
    single read is not a measurement."""
    dev, dll = opened(monkeypatch, [b"", ack_for(t.CMD_UPLOAD_PNG)])
    assert dev.write(pack_rgb565(Image.new("RGB", t.NATIVE), LITTLE),
                     (0, 0, *t.NATIVE)) == 0xC8
    assert dev.missed_ack == 0


def test_no_acknowledgement_returns_none_so_the_link_can_count_it(monkeypatch):
    """`link.py` resets after three `None`s — so `None` must mean exactly 'no answer'."""
    dev, dll = opened(monkeypatch, [])
    assert dev.write(pack_rgb565(Image.new("RGB", t.NATIVE), LITTLE),
                     (0, 0, *t.NATIVE)) is None
    assert dev.missed_ack == 1


def test_a_reply_for_another_command_is_not_counted_as_this_ones(monkeypatch):
    """Charging one frame's failure to another is worse than missing it."""
    dev, dll = opened(monkeypatch, [ack_for(t.CMD_SYNC)] * t.ACK_ATTEMPTS)
    assert dev.write(pack_rgb565(Image.new("RGB", t.NATIVE), LITTLE),
                     (0, 0, *t.NATIVE)) is None
    assert dev.missed_ack == 1


def test_brightness_is_clamped_and_scaled_to_the_wire_range(monkeypatch):
    dev, dll = opened(monkeypatch, [ack_for(t.CMD_BRIGHTNESS)] * 3)
    dev.set_brightness(500)
    dev.set_brightness(-5)
    dev.set_brightness(50)
    # The value rides in the encrypted header, so read it back the only honest way:
    # decrypt what actually went out. Byte 8 — the same field an upload uses for its
    # payload size; at any other offset the panel acknowledges and goes dark.
    from Crypto.Cipher import DES
    seen = []
    for packet in dll.writes:
        plain = DES.new(t.KEY, DES.MODE_CBC, t.KEY).decrypt(packet[:504])
        assert plain[0] == t.CMD_BRIGHTNESS
        seen.append(plain[8])
    assert seen == [102, 0, 51]


def test_a_command_carrying_a_value_carries_no_payload(monkeypatch):
    """Byte 8 is shared with the upload's size field, so the two must never meet."""
    dev, _ = opened(monkeypatch)
    with pytest.raises(Exception):
        dev._command(t.CMD_BRIGHTNESS, value=40, payload=b"x")


def test_capabilities_are_fixed_regardless_of_the_asked_canvas():
    caps = t.caps_for((800, 480))
    assert caps.canvas == (1280, 720)
    assert caps.native == (720, 1280)
    assert caps.rotate == 90
    assert caps.byte_order == LITTLE
    assert caps.rect_updates is False
    assert caps.acked is True


def test_only_a_known_model_is_claimed():
    """An unknown TURZX must be NOT SEEN rather than drawn with wrong geometry."""
    assert set(t.MODELS) == {0x0050, 0x0092}
    assert t.MODELS[0x0050] == (720, 1280)
    assert t.MODELS[0x0092] == (462, 1920)
    assert set(t.MODEL_NAMES.values()) == set(t.MODELS), "a model nobody can name"


# -- two models, one driver ---------------------------------------------------


def test_the_selector_decides_the_geometry():
    caps = t.caps_for(selector={"model": "9.2"})
    assert caps.native == (462, 1920)
    assert caps.canvas == (1920, 462)
    assert caps.rotate == 90 and caps.acked and not caps.rect_updates


@pytest.mark.parametrize("selector", [None, {}, {"port_path": "5"}, {"model": None},
                                      {"model": "5.2"}, {"model": 5.2}])
def test_an_entry_without_a_model_still_means_the_first_screen(selector):
    """Every panel.json written before the key existed has to keep drawing."""
    assert t.caps_for(selector=selector).canvas == (1280, 720)


def test_a_model_written_as_a_number_is_the_same_model():
    assert t.caps_for(selector={"model": 9.2}).canvas == (1920, 462)


def test_an_unknown_model_is_a_driver_error():
    with pytest.raises(DriverError, match="8.8"):
        t.caps_for(selector={"model": "8.8"})


class FakeHandle:
    def __init__(self, pid, name):
        self.pid = pid
        self.name = name
        self.released = 0

    def release(self):
        self.released += 1


def desk(monkeypatch, *pids):
    """Targets as `discover` would list them, index counted within a model."""
    counts, out = {}, []
    for n, pid in enumerate(pids):
        index = counts.get(pid, 0)
        counts[pid] = index + 1
        out.append(t.Target(backend=t.NAME, index=index, port_path=str(n + 3),
                            handle=FakeHandle(pid, n)))
    monkeypatch.setattr(t, "discover", lambda options=None: out)

    class Opened:
        def __init__(self, found, dll_path=None):
            self.found = found

        def open(self):
            return self

    monkeypatch.setattr(t, "Turzx", Opened)
    return out


def test_the_model_picks_the_glass_when_both_are_plugged_in(monkeypatch):
    small, wide = desk(monkeypatch, 0x0050, 0x0092)
    assert t.open_panel({"model": "9.2"}).found is wide.handle
    assert small.handle.released == 1 and wide.handle.released == 0


def test_without_a_model_the_wide_one_is_never_taken(monkeypatch):
    small, wide = desk(monkeypatch, 0x0092, 0x0050)[::-1]
    assert t.open_panel({}).found is small.handle


def test_a_port_of_the_other_model_is_not_found(monkeypatch):
    """The port chain is right and the model is not: refusing is the only answer that
    cannot draw a 1280x720 picture on a 462x1920 glass."""
    small, wide = desk(monkeypatch, 0x0050, 0x0092)
    with pytest.raises(DriverError):
        t.open_panel({"port_path": wide.port_path})
    assert small.handle.released == 1 and wide.handle.released == 1


def test_index_counts_within_a_model(monkeypatch):
    first, small, second = desk(monkeypatch, 0x0092, 0x0050, 0x0092)
    assert t.open_panel({"model": "9.2", "index": 1}).found is second.handle


def test_find_all_numbers_each_model_from_zero(monkeypatch):
    """The other half: what `--list` prints is what `open_panel` understands."""
    import ctypes as C

    pids = [0x0092, 0x0050, 0x0092]

    class Bus:
        def libusb_get_device_list(self, ctx, ref):
            arr = (C.c_void_p * len(pids))(*range(1, len(pids) + 1))
            self.keep = arr
            C.cast(ref, C.POINTER(C.POINTER(C.c_void_p)))[0] = C.cast(
                arr, C.POINTER(C.c_void_p))
            return len(pids)

        def libusb_get_device_descriptor(self, dev, ref):
            ref._obj.idVendor = t.VID
            ref._obj.idProduct = pids[dev - 1]
            return 0

        def libusb_ref_device(self, dev):
            return dev

        def libusb_get_bus_number(self, dev):
            return 1

        def libusb_get_device_address(self, dev):
            return dev

        def libusb_free_device_list(self, lst, unref):
            pass

    bus = Bus()
    monkeypatch.setattr(t, "load", lambda p=None: bus)
    monkeypatch.setattr(t, "context", lambda p=None: None)
    monkeypatch.setattr(t, "port_chain", lambda dll, dev: (dev,))
    assert [(f.pid, f.index) for f in t.find_all()] == [
        (0x0092, 0), (0x0050, 0), (0x0092, 1)]


def test_an_opened_wide_screen_answers_for_its_own_glass(monkeypatch):
    """link.py refuses a device whose canvas differs from what its module promised."""
    dll = FakeDll()
    monkeypatch.setattr(t, "load", lambda dll_path=None: dll)
    dev = t.Turzx(t.Found(dll, ptr=1, bus=1, ports=(4,), address=8, pid=0x0092, index=0))
    assert dev.caps.canvas == t.caps_for(selector={"model": "9.2"}).canvas
    assert (dev.width, dev.height) == (462, 1920)


def test_the_wide_frame_goes_out_as_a_portrait_rgba_png(monkeypatch):
    dll = FakeDll([None, ack_for(t.CMD_SYNC), ack_for(t.CMD_UPLOAD_PNG)])
    monkeypatch.setattr(t, "load", lambda dll_path=None: dll)
    dev = t.Turzx(t.Found(dll, ptr=1, bus=1, ports=(4,), address=8, pid=0x0092, index=0))
    dev.open()
    dll.writes[:] = []
    payload = pack_rgb565(Image.new("RGB", (462, 1920), (10, 20, 30)), LITTLE)
    assert dev.write(payload, (0, 0, 462, 1920)) == 0xC8
    img = Image.open(io.BytesIO(dll.writes[0][t.PACKET:]))
    assert img.size == (462, 1920) and img.mode == "RGBA"
