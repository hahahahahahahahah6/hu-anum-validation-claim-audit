import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from hu_anum_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('ANUM', 'ANUM number', 'Hungarian VAT', 'Hungary VAT', 'Kozossegi adoszam', 'hu.anum'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate identification number', 'We check personal identification number', 'We validate HU', 'We validate VAT number', 'We check tax number'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate ANUM\n```\n~~~\ncheck Hungarian VAT\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.hu.anum\nstdnum.hu.anum.validate(x)', 'import stdnum.hu.anum as c\nc.is_valid(x)', 'from stdnum.hu import anum as c\nc.validate(x)', 'from stdnum.hu.anum import validate as v\nv(x)', 'validate_anum(x)', 'is_valid_hu_anum(x)', 'check_hungarian_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.hu.anum import validate as v\nv = other\nv(x)', 'from stdnum.hu import anum as c\nc = other\nc.validate(x)', 'validate_anum = other\nvalidate_anum(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.hr.oib', 'stdnum.gr.vat', 'stdnum.gb.vat', 'stdnum.vatin', 'stdnum.iso7064.mod_11_10'):
            package, name = module.rsplit('.', 1)
            for source in ('import %s\n%s.validate(x)' % (module, module), 'import %s as c\nc.is_valid(x)' % module, 'from %s import validate as validate_anum\nvalidate_anum(x)' % module, 'from %s import %s as c\nc.validate(x)' % (package, name)):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate ANUM.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.hu.anum import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'hu_anum_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-hu-anum-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate ANUM.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.hu.anum import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-hu-anum-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check ANUM.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'hu_anum_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'hu_anum_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.hu
        from stdnum.hu import anum
        self.assertEqual({'anum'}, {m.name for m in pkgutil.iter_modules(stdnum.hu.__path__)})
        for name in ('compact', 'checksum', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(anum, name)))
        for name in ('format', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(anum, name), name)

    def test_valid_and_errors(self):
        from stdnum.hu import anum
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for value in ('12892312', 'HU12892312', 'hu12892312', 'Hu 1289 2312', ' 12892312 ', '１２８９２３１２'):
            with self.subTest(value=value):
                self.assertEqual(anum.validate(value), '12892312')
                self.assertTrue(anum.is_valid(value))
        for value in ('00000000', '11111111'):
            self.assertEqual(anum.validate(value), value)
            self.assertTrue(anum.is_valid(value))
        cases = ((InvalidFormat, ('', ' ', 'HU', '1289231A', 'HUHU12892312', '128_92312', '128.92312', '+12892312')), (InvalidLength, ('1289231', '128923123')), (InvalidChecksum, ('12892313', 'HU12892313')))
        for error, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        anum.validate(value)
                    self.assertFalse(anum.is_valid(value))

    def test_compact(self):
        from stdnum.hu import anum
        for value, expected in (('HU-12892312', '12892312'), ('hu12892312', '12892312'), ('HUHU12892312', 'HU12892312'), ('', ''), ('HU', ''), ('128_92312', '128_92312'), ('128.92312', '128.92312'), ('+12892312', '+12892312')):
            self.assertEqual(anum.compact(value), expected)

    def test_checksum(self):
        from stdnum.hu import anum
        for value, expected in (('12892312', 0), ('12892313', 1), ('', 0), ('12', 3)):
            self.assertEqual(anum.checksum(value), expected)
        with self.assertRaises(ValueError):
            anum.checksum('abc')
