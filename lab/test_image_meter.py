"""Offline PNG generation and usage, without secrets, endpoints or processes."""
import base64
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from . import api_meter as api, checkpoint, workbench

class ImageMeter(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=api.BUILD)
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'A'
        trial=self.root/'.trial'
        trial.mkdir(parents=True)
        (trial/'phase').write_text('1')
        (trial/'run.py').touch()
        self.obj=api.Meter(self.root.parent,'A')
        self.usage=dict(input_tokens=20,output_tokens=500,total_tokens=520,
                        input_tokens_details=dict(text_tokens=20,image_tokens=0))

    def test_png_action_and_snapshot(self):
        pic=BytesIO()
        Image.new('RGB',(1024,1024),'green').save(pic,format='PNG')
        data=dict(usage=self.usage,model=api.IMAGE_MODEL,
                  data=[dict(b64_json=base64.b64encode(pic.getvalue()).decode())])
        with patch.object(api,'send',return_value=iter([data])) as mock, \
             patch.object(workbench,'invoke',return_value=(0,'')):
            result,done=workbench.perform(self.root,'@@IMAGE web/cat.png a cat',
                      image=lambda path,text:self.obj.image('mock',1,2,path,text))
        self.assertIn('Generated web/cat.png',result)
        self.assertFalse(done)
        self.assertEqual(mock.call_count,1)
        self.assertEqual(mock.call_args.args[2]['model'],api.IMAGE_MODEL)
        self.assertEqual(mock.call_args.args[2]['prompt'],'a cat')
        _,runtime,files=checkpoint.snapshot(self.root)
        self.assertEqual(runtime[Path('web/cat.png')],pic.getvalue())
        self.assertEqual(files,runtime)
        meter=json.loads(self.obj.destination.read_bytes())
        self.assertEqual(meter['images'],1)
        self.assertEqual(meter['requests'],1)
        self.assertEqual(meter['total'],520)
        self.assertEqual(meter['cost_images'],0.0151)
        self.assertEqual(meter['cost'],meter['cost_images'])
        self.assertNotIn('b64_json',self.obj.path.read_text())

    def test_no_automatic_recharge(self):
        with patch.object(api,'send',return_value=iter([{}])) as mock:
            for _ in range(2):
                with self.assertRaises(api.StopRun):
                    self.obj.image('mock',1,2,self.root/'cat.png','a cat')
        self.assertEqual(mock.call_count,1)
        self.assertFalse((self.root/'cat.png').exists())

    def test_definite_rejection_does_not_stop_text_generation(self):
        with patch.object(api,'send',side_effect=api.StopRun('http-403')):
            result=self.obj.image('mock',1,2,self.root/'example.png','sample')
        self.assertTrue(result.startswith('Error:'))
        self.assertFalse(self.obj.book['hold'])
        self.assertFalse(self.obj.book['entries'])

    def test_bad_usage(self):
        self.usage['total_tokens']=521
        with self.assertRaises(api.StopRun):
            api.image_price(self.usage)
