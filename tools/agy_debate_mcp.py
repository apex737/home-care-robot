"""agy(Antigravity CLI)와 토론하는 MCP 서버 (stdio, 표준 라이브러리만).

도구 하나: agy_ask(prompt, conversation_id=None)
  - 내부에서 `agy -p <prompt> --output-format json --sandbox` 를 실행하고 답과 conversation_id 를 돌려준다.
  - conversation_id 를 넘기면 같은 대화를 이어 간다 (여러 차례 반박·재반박).
  - agy 는 파일을 고칠 수 있는 에이전트라서: 작업 폴더를 빈 전용 폴더로 두고, --sandbox 로 실행하고,
    새 대화 첫 메시지에 '파일·명령 금지, 텍스트로만 답' 지시를 붙인다.

등록 (이 PC 사용자 범위):
    claude mcp add --scope user agy-debate -- <python> C:/work/SSAFY_FINAL/tools/agy_debate_mcp.py
환경 변수: AGY_PATH (기본: PATH 의 agy), AGY_DEBATE_DIR (기본: %LOCALAPPDATA%/agy-debate-ws)
"""
import json
import os
import shutil
import subprocess
import sys

PROTOCOL = '2025-06-18'
MAX_PROMPT = 24000          # Windows 명령줄 길이 한도(약 32K) 안
PREAMBLE = ('[역할] 너는 설계 토론 상대다. 상대(Claude)의 주장을 검토해 동의할 점, 반박할 점, 빠진 위험을 근거와 함께 말한다. '
            '파일을 만들거나 수정하지 말고, 명령을 실행하지 말고, 답은 텍스트로만 한다. 한국어로 답한다.\n\n')

TOOL = {
    'name': 'agy_ask',
    'description': ('agy(Antigravity CLI)에 질문하거나 토론 메시지를 보내고 답을 받는다. '
                    '새 토론은 conversation_id 없이, 이어서 반박할 때는 이전 결과의 conversation_id 를 넘긴다. '
                    '한 번에 수 초~수십 초 걸린다. 보낸 내용은 사용자 계정으로 agy 서비스에 전송된다.'),
    'inputSchema': {
        'type': 'object',
        'properties': {
            'prompt': {'type': 'string', 'description': '보낼 메시지 (주장, 질문, 반박)'},
            'conversation_id': {'type': 'string', 'description': '이어 갈 대화 ID (없으면 새 대화)'},
            'effort': {'type': 'string', 'enum': ['low', 'medium', 'high', 'xhigh', 'max'],
                       'description': 'agy 추론 강도 (기본: agy 설정)'},
            'timeout_sec': {'type': 'integer', 'description': '최대 대기 초 (기본 300)'},
        },
        'required': ['prompt'],
    },
}


def agy_path():
    return os.environ.get('AGY_PATH') or shutil.which('agy') or os.path.expandvars(r'%LOCALAPPDATA%\agy\bin\agy.exe')


def work_dir():
    d = os.environ.get('AGY_DEBATE_DIR') or os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
                                                         'agy-debate-ws')
    os.makedirs(d, exist_ok=True)
    return d


def ask(args):
    prompt = str(args.get('prompt') or '').strip()
    if not prompt:
        return None, 'prompt 가 비었습니다'
    cid = args.get('conversation_id')
    text = prompt if cid else PREAMBLE + prompt
    if len(text) > MAX_PROMPT:
        return None, f'메시지가 너무 깁니다 ({len(text)}자 > {MAX_PROMPT}자). 요약해서 나눠 보내세요'
    t = int(args.get('timeout_sec') or 300)
    cmd = [agy_path(), '-p', text, '--output-format', 'json', '--sandbox', '--print-timeout', f'{t}s']
    if cid:
        cmd += ['--conversation', str(cid)]
    if args.get('effort'):
        cmd += ['--effort', str(args['effort'])]
    try:
        r = subprocess.run(cmd, cwd=work_dir(), capture_output=True, timeout=t + 30,
                           stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return None, f'agy 를 찾지 못했습니다: {cmd[0]} (AGY_PATH 로 지정)'
    except subprocess.TimeoutExpired:
        return None, f'agy 응답이 {t + 30}초 안에 오지 않았습니다'
    out = r.stdout.decode('utf-8', 'replace').strip()
    err = r.stderr.decode('utf-8', 'replace').strip()
    try:
        d = json.loads(out.splitlines()[-1]) if out else {}
    except (json.JSONDecodeError, IndexError):
        return None, f'agy 출력을 읽지 못했습니다 (exit {r.returncode}): {out[-800:]} {err[-800:]}'
    if d.get('status') != 'SUCCESS':
        return None, f'agy 실패 (exit {r.returncode}, status {d.get("status")}): {d.get("response") or err[-800:]}'
    return {'response': d.get('response', ''), 'conversation_id': d.get('conversation_id'),
            'duration_seconds': d.get('duration_seconds'),
            'total_tokens': (d.get('usage') or {}).get('total_tokens')}, None


def reply(msg_id, result=None, error=None):
    m = {'jsonrpc': '2.0', 'id': msg_id}
    if error is not None:
        m['error'] = error
    else:
        m['result'] = result
    sys.stdout.buffer.write((json.dumps(m, ensure_ascii=False) + '\n').encode('utf-8'))
    sys.stdout.buffer.flush()


def handle(m):
    method, mid = m.get('method'), m.get('id')
    if mid is None:                       # 알림 (notifications/initialized 등): 답하지 않음
        return
    if method == 'initialize':
        ver = (m.get('params') or {}).get('protocolVersion') or PROTOCOL
        reply(mid, {'protocolVersion': ver, 'capabilities': {'tools': {}},
                    'serverInfo': {'name': 'agy-debate', 'version': '0.1.0'}})
    elif method == 'ping':
        reply(mid, {})
    elif method == 'tools/list':
        reply(mid, {'tools': [TOOL]})
    elif method == 'tools/call':
        p = m.get('params') or {}
        if p.get('name') != 'agy_ask':
            reply(mid, error={'code': -32602, 'message': f'모르는 도구: {p.get("name")}'})
            return
        res, err = ask(p.get('arguments') or {})
        if err:
            reply(mid, {'content': [{'type': 'text', 'text': err}], 'isError': True})
        else:
            body = (f'{res["response"]}\n\n---\nconversation_id: {res["conversation_id"]} '
                    f'({res["duration_seconds"]:.1f}초, {res["total_tokens"]} 토큰)')
            reply(mid, {'content': [{'type': 'text', 'text': body}], 'structuredContent': res})
    else:
        reply(mid, error={'code': -32601, 'message': f'지원하지 않는 메서드: {method}'})


def main():
    for raw in sys.stdin.buffer:
        line = raw.decode('utf-8', 'replace').strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            handle(m)
        except Exception as e:            # 서버가 죽지 않게
            if m.get('id') is not None:
                reply(m['id'], error={'code': -32603, 'message': str(e)})


if __name__ == '__main__':
    main()
