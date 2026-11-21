"""Offline, synthetic tests for GenCAD net connectivity and integrity checks."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('gencad', ROOT / 'tools/gencad.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

FIXTURE = '''$HEADER
GENCAD 1.4
$ENDHEADER
$BOARD
LINE 0 0 1 1
$ENDBOARD
$SHAPES
SHAPE A
PIN 1 P1 0 0 TOP
PIN 2 P2 1 1 TOP
SHAPE B
PIN 1 P3 2 2 TOP
PIN 2 P4 3 3 TOP
$ENDSHAPES
$COMPONENTS
COMPONENT J4004
SHAPE A 0 0
LAYER TOP
COMPONENT BIOS_A1
SHAPE B 0 0
LAYER TOP
$ENDCOMPONENTS
$DEVICES
DEVICE A
PART Sample
$ENDDEVICES
$SIGNALS
SIGNAL SB_SPI_CLK
NODE J4004 1
NODE BIOS_A1 1
SIGNAL NC
NODE J4004 2
NODE BIOS_A1 2
$ENDSIGNALS'''

class SignalTopologyTests(unittest.TestCase):
    def fixture(self, content=FIXTURE):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        path = Path(self.tempdir.name) / 'fixture.gcad'
        path.write_text(content)
        return path

    def test_source_closes_at_endsignals_without_final_end(self):
        r = module.analyze(self.fixture(), ('J4004',), ('SB_SPI_CLK',))
        self.assertTrue(r['complete'], r['issues'])
        self.assertEqual(r['counts']['signals'], 2)
        self.assertEqual(r['counts']['nodes'], 4)
        self.assertEqual(r['components'][0]['net_memberships'][0]['peer_sample'][0]['component'], 'BIOS_A1')

    def test_nc_does_not_create_peer_edges(self):
        r = module.analyze(self.fixture(), ('J4004',), ('NC',))
        nc = next(c for c in r['components'][0]['net_memberships'] if c['signal'] == 'NC')
        self.assertTrue(nc['is_no_connect'])
        self.assertEqual(nc['peer_sample'], [])
        self.assertTrue(r['nets'][0]['is_no_connect_group'])

    def test_duplicate_pin_to_net_membership_fails(self):
        bad = FIXTURE.replace('NODE J4004 2', 'NODE J4004 1')
        r = module.analyze(self.fixture(bad))
        self.assertFalse(r['complete'])
        self.assertTrue(any('duplicate node membership' in msg for msg in r['issues']))

    def test_orphan_pin_reference_fails(self):
        bad = FIXTURE.replace('NODE BIOS_A1 1', 'NODE BIOS_A1 999')
        r = module.analyze(self.fixture(bad))
        self.assertFalse(r['complete'])
        self.assertTrue(any('missing from shape' in msg for msg in r['issues']))

    def test_partial_file_fails(self):
        bad = FIXTURE.split('$SIGNALS')[0] + '$SIGNALS\nSIGNAL WRONG'
        r = module.analyze(self.fixture(bad))
        self.assertFalse(r['complete'])
        self.assertTrue(any('EOF inside' in msg for msg in r['issues']))

if __name__ == '__main__':
    unittest.main()