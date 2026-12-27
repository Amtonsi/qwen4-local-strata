import sys, unittest, time
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).parent/'strata/4gbVramStrata-v0.2.0-windows-x64'
sys.path.insert(0,str(root))
from serve import ide_tools as ide, shared_runtime as rt
class TestFreefall(unittest.TestCase):
    def test_py_charm_mcp_does_not_wait_for_socket_timeout(self):
        if not ide.detect()['mcp_running']:self.skipTest('PyCharm offline')
        t=time.monotonic()
        self.assertIn('get_file_problems',ide.list_tools())
        self.assertLess(time.monotonic()-t,5)
    def test_freefall_keeps_its_protocol_and_avoids_unrelated_skills(self):
        messages=[{'role':'system','content':'You are Freefall in Guide mode: do not click.'},{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/png;base64,AA=='}},{'type':'text','text':'Task: test\nScreenshot: 768x432 px'}]}]
        self.assertEqual(rt.prepare_messages('strata',messages),messages)
        self.assertEqual(rt.select_profile('strata','qwen4-heretic',messages),'qwen4-standard')
        self.assertEqual(rt.select_profile('qwen-local','qwen4-heretic',messages),'qwen4-heretic')
    def test_text_and_desk_not_redirected(self):
        msgs=[{'role':'user','content':'Привет'}]
        self.assertEqual(rt.select_profile('strata','qwen4-heretic',msgs),'qwen4-heretic')
        self.assertEqual(rt.prepare_messages('qwen-local',msgs),msgs)
        self.assertIn('Отвечай на русском',rt.prepare_messages('local',msgs)[0]['content'])
if __name__=='__main__':unittest.main()
