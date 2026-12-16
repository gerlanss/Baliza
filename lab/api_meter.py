"""OpenAI Responses usage. Store only aggregate meter data and redacted diagnostics.

Rates in nano-USD per token, Standard, no regional uplift, ordinary 30m writes.
https://developers.openai.com/api/docs/pricing
https://developers.openai.com/api/docs/guides/prompt-caching
"""
import base64
from http.client import HTTPSConnection, HTTPException
from ssl import SSLCertVerificationError
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

BASE = Path(__file__).resolve().parents[1]
BUILD = BASE / 'build'
MODEL = 'gpt-6.1-terra'
IMAGE_MODEL = 'gpt-image-2.6-flare'
NANO = 1_000_000_000
MAX_OUTPUT = 48000
TOKENIZER = None
RETRY_DELAYS = (5,10,15,20,25)


class StopRun(Exception):
    """Only safe, fixed error codes are allowed here."""


def _retry_delay(home,seconds):
    deadline=time.monotonic()+seconds
    while True:
        if any((home/file).exists() for file in ('STOP','PAUSE')):
            raise StopRun('retry-cancelled')
        remaining=deadline-time.monotonic()
        if remaining<=0:
            return
        time.sleep(min(.25,remaining))


def transient(error):
    if isinstance(error,SSLCertVerificationError):
        return False
    if isinstance(error,StopRun):
        code=str(error)
        return (code in ('stream-interrupted','temporary-stream-error') or
                code.startswith(('http-408','http-409','http-429','http-5'))
                and not any(x in code for x in ('insufficient_quota','billing_hard_limit_reached')))
    return isinstance(error,(OSError,HTTPException,json.JSONDecodeError))


def tokenizer():
    global TOKENIZER
    if TOKENIZER is None:
        sys.path.insert(0, str(BUILD / 'pawline-tokenizer'))
        os.environ['TIKTOKEN_CACHE_DIR'] = str(BUILD / 'tokenizer-cache')
        import tiktoken
        TOKENIZER = tiktoken.get_encoding('o200k_base')
    return TOKENIZER


def keys():
    path = BUILD / 'pawline-keys.env'
    if path.is_symlink() or path.resolve()!=path or path.stat().st_nlink!=1:
        raise StopRun('invalid-key-file')
    result = {}
    for line in path.read_text('utf-8-sig').splitlines():
        name, sep, value = line.partition('=')
        if sep and name.strip() in ('OPENAI_API_KEY_A','OPENAI_API_KEY_B'):
            arm = name.strip()[-1]
            secret = value.strip().strip('"').strip("'")
            if arm in result or not re.fullmatch(r'[A-Za-z0-9_-]{20,2048}',secret):
                raise StopRun('invalid-key-file')
            result[arm] = secret
    if set(result)!=set('AB') or result['A']==result['B']:
        raise StopRun('two-distinct-keys-required')
    return result


def put(path, data, *, preview=False):
    blob = json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
    temp = path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        temp.write_bytes(blob)
        attempts = 3 if preview else 60
        for n in range(attempts):
            try:
                temp.replace(path)
                return True
            except PermissionError:
                if n == attempts - 1:
                    raise
                time.sleep(min(.02 * (n + 1), .1))
    except OSError:
        # A dashboard reader may lock the previous frame on Windows. Drop only
        # that sample. Ledgers, conversations and terminal states remain strict.
        if not preview:
            raise
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def number(value):
    if type(value)!=int or not 0<=value<=2_000_000:
        raise StopRun('invalid-usage')
    return value


def price(usage):
    inp, out = number(usage['input_tokens']), number(usage['output_tokens'])
    d = usage.get('input_tokens_details') or {}
    cached = number(d['cached_tokens'])
    write = d.get('cache_write_tokens')
    written = number(write if write is not None else 0)
    long_writes = number((d.get('cache_write_tokens_details') or {}).get('ttl_12h_tokens',0))
    reasoning = number((usage.get('output_tokens_details') or {}).get('reasoning_tokens',0))
    if (cached + written > inp or long_writes > written or reasoning > out
            or usage.get('total_tokens', inp+out)!=inp+out):
        raise StopRun('inconsistent-usage')
    rate = 2 if inp>272000 else 1
    costs = dict(cost_input=(inp-cached-written)*1000*rate, cost_cached=cached*50*rate,
                 cost_write=(written+long_writes)*1250*rate, cost_output=out*(7500 if rate==2 else 5000))
    return dict(input=inp,cached=cached,cache_write=write,output=out,reasoning=reasoning,
                total=inp+out,cost=sum(costs.values()),**costs)


def image_price(usage):
    inp,out=number(usage['input_tokens']),number(usage['output_tokens'])
    detail=usage['input_tokens_details']
    text=number(detail['text_tokens'])
    images=number(detail['image_tokens'])
    output=usage.get('output_tokens_details') or {}
    if (text+images!=inp or number(usage['total_tokens'])!=inp+out or
            number(output.get('image_tokens',out))!=out or output.get('text_tokens',0) or
            detail.get('cached_tokens',0)):
        raise StopRun('inconsistent-image-usage')
    charge=text*5000+images*8000
    return dict(kind='image',input=inp,output=out,total=inp+out,reasoning=0,
                cached=0,cache_write=0,cost_input=charge,cost_output=out*30000,
                cost_cached=0,cost_write=0,cost=charge+out*30000)


def send(key,route,body,gate=None):
    """No environment proxies, redirects, SDK retries or raw error bodies."""
    c = HTTPSConnection('api.openai.com',timeout=180)
    try:
        data=json.dumps(body,ensure_ascii=False).encode()
        headers={'Authorization':'Bearer '+key,'Content-Type':'application/json',
                 'Accept':'text/event-stream' if body.get('stream') else 'application/json'}
        if gate is not None:
            if hasattr(gate,'prepare'):
                gate.prepare()
            try:
                c.connect()
            except SSLCertVerificationError:
                raise StopRun('certificate-before-start-failed') from None
            except OSError:
                raise StopRun('connection-before-start-failed') from None
            gate()
        c.request('POST',route,data,headers)
        r=c.getresponse()
        if r.status!=200:
            code = ''
            try:
                data = json.loads(r.read(65536)).get('error',{})
                tag = data.get('code')
                if tag in {'invalid_api_key','insufficient_quota','unsupported_parameter','unsupported_value',
                            'model_not_found','rate_limit_exceeded','invalid_request_error','invalid_value',
                            'billing_hard_limit_reached','invalid_prompt','context_length_exceeded'}:
                    code = '-'+tag
                param = data.get('param')
                if param in {'stream','model','input','store','reasoning','reasoning.effort','max_output_tokens',
                             'temperature','service_tier','prompt_cache_key'}:
                    code += '-'+param
            except Exception:
                pass
            raise StopRun('http-'+str(r.status)+code)
        if not body.get('stream') or 'application/json' in r.getheader('Content-Type',''):
            yield json.loads(r.read(16_000_000 if route=='/v1/images/generations' else 5_000_000))
            return
        while True:
            line = r.readline(5_000_000)
            if not line or line.strip()==b'data: [DONE]':
                return
            if line.startswith(b'data:'):
                event = json.loads(line[5:])
                yield event
                if event.get('type') in ('response.completed','response.failed','response.incomplete','error'):
                    return
    finally:
        c.close()


def output_capacity(payload,counted):
    # Per-response context bound only. No dollar ceiling.
    if counted>225000 or len(json.dumps(payload,ensure_ascii=False).encode())>850000:
        raise StopRun('context-limit')
    return MAX_OUTPUT


def draft(home,arm,visible):
    # Expose only generated source lines, never reasoning events or the prompt.
    if __package__:
        from .workbench import normalize
    else:
        from workbench import normalize
    visible=normalize(visible)
    found=list(re.finditer(r"(?m)^@@(?:WRITE|APPEND|REPLACE) ([\w./-]{1,180})\r?$",visible))
    if not found:
        return
    latest=found[-1]
    content=visible[latest.end():].split('\n@@END')[0].lstrip('\r\n')
    lines=content.splitlines()
    if not lines:
        return
    return put(home/('draft-'+arm+'.json'),dict(at=time.time(),name=latest.group(1),
        lines=[line[:320] for line in lines[-32:]],count=len(lines)), preview=True)


class Meter:
    def __init__(self,home,arm):
        self.home, self.arm = home,arm
        self.destination = home/arm/'.trial/meter.json'
        # The source of truth is kept outside the experiment workspaces.
        self.path = home/('usage-'+arm+'.json')
        if self.path.exists():
            self.book=json.loads(self.path.read_text('utf8'))
        else:
            self.book=dict(entries=[],hold=0,cache_key=uuid.uuid4().hex,model=MODEL,reasoning='xhigh')
            put(self.path,self.book)
        self.last=0
        self.pending=None
        self.skipped_samples=0
        self.publish('paused' if self.book['hold'] else 'waiting')

    @property
    def spent(self):
        return sum(x['cost'] for x in self.book['entries'])

    def publish(self,status,visible=''):
        values = self.book['entries']
        stats = {k:sum(row[k] for row in values) for k in ('input','output','cached','reasoning','total',
                 'cost','cost_input','cost_output','cost_cached','cost_write')}
        stats['cache_write'] = (sum(row['cache_write'] for row in values)
                                 if values and all(r['cache_write'] is not None for r in values) else None)
        images=[r for r in values if r.get('kind')=='image']
        stats.update(images=len(images),cost_images=sum(r['cost'] for r in images))
        history=self.book.get('retries',[])
        current=history[-1] if history and status=='retrying' else {}
        stats.update(retries=len(history),uncertain=sum(bool(r.get('uncertain')) for r in history),
                     retry=current.get('attempt'),retry_delay=current.get('delay'))
        for k in stats:
            if k.startswith('cost'):
                stats[k] /= NANO
        approx=len(tokenizer().encode_ordinary(visible)) if visible else None
        provisional = (self.pending*1000 + (approx or 0)*5000)/NANO if self.pending is not None else None
        stats.update(status=status,requests=len(values),limit=None,at=time.time(),
                     pending_chars=len(visible),pending_input=self.pending,pending_output=approx,
                     pending_cost=provisional,reserved=None)
        stats["skipped_samples"] = self.skipped_samples
        if not put(self.destination,stats,preview=status in ('running','checking','retrying','imaging')):
            self.skipped_samples += 1
        self.last=time.monotonic()

    def retry_wait(self,phase,turn,kind,attempt,reason,uncertain=False):
        delay=RETRY_DELAYS[attempt-1]
        self.book.setdefault('retries',[]).append(dict(
            phase=phase,turn=turn,kind=kind,attempt=attempt,delay=delay,
            reason=reason,uncertain=uncertain,at=time.time()))
        put(self.path,self.book)
        self.publish('retrying')
        print(self.arm,kind,'retry',attempt,'in',delay,'s',reason,flush=True)
        _retry_delay(self.home,delay)

    def exchange(self,key,route,body,phase,turn,kind,gate=None):
        """Retry only the failed exchange, never a completed turn or filesystem action."""
        status={'count':'checking','image':'imaging','text':'running'}[kind]
        for attempt in range(len(RETRY_DELAYS)+1):
            if attempt:
                self.publish(status)
                if kind=='text':
                    yield {'type':'retry.restart'}
            if any((self.home/file).exists() for file in ('STOP','PAUSE')):
                raise StopRun('retry-cancelled')
            try:
                stream=send(key,route,body,gate=gate) if gate is not None else send(key,route,body)
                for event in stream:
                    if kind!='text':
                        yield event
                        return
                    name=event.get('type')
                    if name=='error' and event.get('code') in ('server_error','rate_limit_exceeded'):
                        raise StopRun('temporary-stream-error')
                    yield event
                    if name in ('response.completed','response.incomplete','response.failed','error') or 'usage' in event:
                        return
                raise StopRun('stream-interrupted')
            except (OSError,HTTPException,json.JSONDecodeError,StopRun) as error:
                if not transient(error) or gate is not None and not getattr(gate,'released',True):
                    raise
                if attempt>=len(RETRY_DELAYS):
                    raise StopRun('retry-limit-'+kind) from None
                # A released launch gate is one-shot. Do not replay the peer's request.
                gate=None
                reason=str(error) if isinstance(error,StopRun) else type(error).__name__
                uncertain=kind!='count' and not reason.startswith(('http-429','http-409'))
                self.retry_wait(phase,turn,kind,attempt+1,reason,uncertain)

    def image(self,key,phase,turn,path,prompt):
        """Generate a local static asset. No credentials or image bytes enter agent history."""
        from PIL import Image
        if self.book['hold'] or (self.home/'STOP').exists():
            raise StopRun('image-on-hold')
        if (not path.is_relative_to(self.home/self.arm) or path.resolve()!=path
                or path.suffix.lower()!='.png' or key in prompt):
            raise StopRun('blocked-image-path-or-prompt')
        body=dict(model=IMAGE_MODEL,prompt=prompt,n=1,size='1024x1024',
                  output_format='png',quality='medium')
        self.book['hold']=1
        put(self.path,self.book)
        self.publish('imaging')
        try:
            result=next(self.exchange(key,'/v1/images/generations',body,phase,turn,'image'))
        except StopRun as e:
            if not str(e).startswith(('http-400','http-403','http-404','http-429')):
                raise
            self.book['hold']=0
            put(self.path,self.book)
            self.publish('checking')
            return 'Error: Image request declined ('+str(e)+'). No image saved.'
        except Exception:
            raise StopRun('unconfirmed-image-response') from None
        if not result.get('usage'):
            raise StopRun('unconfirmed-image-usage')
        row=image_price(result['usage'])
        row.update(phase=phase,turn=turn,at=time.time(),model=IMAGE_MODEL)
        self.book['entries'].append(row)
        self.book['hold']=0
        put(self.path,self.book)
        self.publish('checking')
        if result.get('model',IMAGE_MODEL).split('-20')[0]!=IMAGE_MODEL:
            raise StopRun('unexpected-image-model')
        try:
            raw=base64.b64decode(result['data'][0]['b64_json'],validate=True)
            with Image.open(BytesIO(raw),formats=['PNG']) as asset:
                if asset.size!=(1024,1024):
                    raise StopRun('unexpected-image-size')
                asset.verify()
        except (KeyError,IndexError,TypeError,ValueError,OSError,SyntaxError):
            return 'Error: Unusable image response. No image saved.'
        temp=path.with_name('.'+uuid.uuid4().hex+'.tmp')
        try:
            with temp.open('xb') as f:
                f.write(raw)
            if path.resolve()!=path:
                raise StopRun('blocked-image-path')
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        return 'Generated '+path.relative_to(self.home/self.arm).as_posix()+' (1024x1024 PNG).'

    def generate(self,key,messages,phase,turn,gate=None):
        if self.book['hold']:
            raise StopRun('unresolved-previous-request')
        self.publish('checking')
        base = dict(model=MODEL,reasoning=dict(effort='xhigh'),input=messages)
        result = next(self.exchange(key,'/v1/responses/input_tokens',base,phase,turn,'count'))
        inp = number(result['input_tokens'])
        capacity=output_capacity(base,inp)
        self.book['hold']=1
        put(self.path,self.book)
        self.pending=inp
        self.publish('running')
        body=dict(**base,store=False,stream=True,max_output_tokens=capacity,
                  service_tier='default',prompt_cache_key=self.book['cache_key'])
        answer=None
        visible=''
        try:
            for event in self.exchange(key,'/v1/responses',body,phase,turn,'text',gate=gate):
                kind=event.get('type')
                if kind=='retry.restart':
                    visible=''
                    continue
                if kind=='response.output_text.delta':
                    visible+=event.get('delta','')
                if time.monotonic()-self.last>=.65:
                    self.publish('running',visible)
                    if draft(self.home,self.arm,visible) is False:
                        self.skipped_samples += 1
                if kind in ('response.completed','response.incomplete','response.failed'):
                    answer=event['response']
                    break
                if 'usage' in event and ('output' in event or 'output_text' in event):
                    answer=event
                    break
                if kind=='error':
                    raise StopRun('stream-error')
        except StopRun as error:
            if str(error).startswith(('http-400','http-401','http-403','http-404','http-429',
                                      'start-aborted','connection-before-start-failed','certificate-before-start-failed')):
                self.book['hold']=0
                put(self.path,self.book)
                self.pending=None
            raise
        if not answer or not answer.get('usage'):
            raise StopRun('unconfirmed-usage')
        row = price(answer['usage'])
        row.update(phase=phase,turn=turn,precount=inp,at=time.time(),model=MODEL,effort='xhigh')
        self.book['entries'].append(row)
        self.book['hold']=0
        put(self.path,self.book)
        self.pending=None
        self.publish('checking')
        if answer.get('model',MODEL).split('-20')[0]!=MODEL or answer.get('service_tier') not in (None,'default','standard'):
            raise StopRun('unexpected-model-or-tier')
        if (answer.get('reasoning') or {}).get('effort','xhigh')!='xhigh':
            raise StopRun('unexpected-effort')
        if answer.get('status') not in (None,'completed','incomplete'):
            raise StopRun('response-failed')
        # Separate emitted messages so an introductory sentence cannot swallow
        # the first protocol line of the next message.
        text = '\n'.join(part.get('text','') for item in answer.get('output',[])
                       if item.get('type')=='message' for part in item.get('content',[])
                       if part.get('type')=='output_text')
        return text or answer.get('output_text') or visible
