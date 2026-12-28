"""A private servicer with its own PDF, tested independently of agency forms."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from helpers import ROOT, home
from reportlab.pdfgen.canvas import Canvas
from draw import Job
from template import fingerprint


class Beta(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        env = patch.dict('os.environ', {})
        env.start()
        self.addCleanup(env.stop)
        home(self.dir / 'cache')
        self.p = shutil.copytree(ROOT/'examples/reserve-fannie-mae', self.dir/'test', ignore=shutil.ignore_patterns('out*', 'closed.json'))
        self.project = json.loads((self.p/'project.json').read_text())
        self.data = json.loads((self.p/'draws/01/draw.json').read_text())
        pdf = self.p/'request.pdf'
        c = Canvas(str(pdf))
        for i, field in enumerate(['closing', 'amount']):
            c.acroForm.textfield(name=field, x=80, y=600-i*40)
        c.drawString(60, 200, 'Authorized signature ____________________')
        c.showPage()
        c.save()
        self.form = {'form_sha256':fingerprint(pdf), 'fields':{'closing':'{closing}', 'amount':'{total}'}}
        self.project['lender_forms'] = [{'form':'request.pdf','map':'map.json'}]

    def job(self):
        for path, obj in [('project.json', self.project), ('draws/01/draw.json', self.data), ('map.json', self.form)]:
            (self.p/path).write_text(json.dumps(obj))
        return Job(self.p, 1)

    def test_wrong_closing(self):
        self.form['fields']['closing'] = '{available}'
        self.assertFalse(self.job().ok)
        self.form['fields']['closing'] = '{closing}'
        self.assertTrue(self.job().ok)

    def test_missing_closing(self):
        self.form['fields'].pop('closing')
        self.assertFalse(self.job().ok)

    def test_signer_reminder(self):
        self.assertIn('lender_request.pdf', ' '.join(self.job().signers()))

    def test_photo(self):
        self.data['lines'][0].pop('photo')
        self.assertTrue(self.job().ok)
        self.project['photos_required'] = True
        self.assertFalse(self.job().ok)

    def test_one_paper_two_lists(self):
        self.project['required_documents'] = [{'name':'Invoice'}]
        self.data['documents'] = [{'name':'Invoice','file':'AP-310.pdf'}]
        self.assertNotIn('file-used-twice', {f['rule'] for f in self.job().findings})
        self.data['documents'][0]['file'] = 'paid_AP-310.pdf'
        self.assertIn('file-used-twice', {f['rule'] for f in self.job().findings})

    def test_register(self):
        self.data['lines'][0]['payment'].pop('ref')
        self.assertIn('payment reference', self.job().report().lower())

    def test_equity_split(self):
        report = Job(ROOT/'examples/construction-loan', 2).report()
        self.assertIn('Lender advance: 173,000.00', report)

    def test_named_statement_must_be_attached(self):
        self.project['required_documents'] = [{'name':'Balance statement'}]
        self.data.pop('lender_balance_file')
        self.assertFalse(self.job().ok)
        self.data['documents'] = [{'name':'Balance statement','file':'statement.pdf'}]
        self.data['lender_balance_file'] = 'statement.pdf'
        self.assertTrue(self.job().ok)
