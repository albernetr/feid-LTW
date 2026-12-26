"""Stand-in for a model server (OpenAI-compatible and Anthropic wire formats) so the assistant can be tested and demoed with no model and no tokens.
Run: python sample_app/fake_llm.py [port]"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, payload):
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        server = self.server
        server.requests.append({'path': self.path, 'headers': {k.lower(): v for k, v in self.headers.items()}, 'body': body})
        if server.required_key and server.required_key not in (self.headers.get('Authorization', ''), self.headers.get('api-key', ''), self.headers.get('x-api-key', '')):
            return self._send(401, {'error': {'message': 'Incorrect API key provided'}})
        if body.get('model') != server.model:
            return self._send(404, {'error': {'message': f'model "{body.get("model")}" not found'}})
        if server.status != 200:
            return self._send(server.status, {'error': {'message': 'boom'}})
        user = body['messages'][-1]['content']
        reply = server.replies.pop(0) if server.replies else server.default_reply(user)
        if self.path.endswith('/messages'):
            return self._send(200, {'content': [{'type': 'text', 'text': reply}], 'role': 'assistant'})
        if self.path.endswith('/chat/completions'):
            return self._send(200, {'choices': [{'message': {'role': 'assistant', 'content': reply}}]})
        self._send(404, {'error': {'message': 'ruta desconocida'}})


def _default_reply(user):
    if user.strip() == 'ping':
        return 'OK'
    if 'Descripción de lo que hay que probar' in user:
        return '```json\n' + json.dumps({'format': 'ltw.spec/1', 'name': 'generado', 'environments': [{'name': 'api', 'base_url': 'http://127.0.0.1:8765'}],
                                         'cases': [{'name': 'health', 'method': 'GET', 'path': '/health', 'environment': 'api', 'assertions': [{'type': 'status', 'expected': 200}]}]}) + '\n```'
    if 'Instrucción de refinamiento' in user and 'actual (JSON):' in user:   # the Specification assistant refines
        item = json.loads(user.split('actual (JSON):', 1)[1].split('\n\nInstrucción de refinamiento', 1)[0])
        if isinstance(item.get('title'), str):
            item['title'] += ' (refinada)'
        return json.dumps(item, ensure_ascii=False)
    if user.startswith('## Banco de trabajo'):   # materialization.bench_agent.step
        talk = user.split('## Conversación', 1)[-1]
        last = talk.split('## Resultados de herramientas')[0].strip().splitlines()[-1]
        if last.startswith('Lo ocurrido: Guardé la petición'):
            return json.dumps({'say': 'Listo: la petición quedó en la colección.', 'calls': []})
        if 'guarda la petición en la colección' in talk.lower():      # the person names the collection at the end
            if 'list_collections:' in user:
                import re
                name = re.search(r'colección (.+)$', last, re.I | re.M)
                return json.dumps({'say': 'La guardo en esa colección.', 'calls': [
                    {'tool': 'save_to_collection', 'collection': name.group(1).strip() if name else 'Sin nombre',
                     'name': 'Pedido guardado', 'note': 'Lo dejó el asistente'}, {'tool': 'save_to_collection'}]})
            return json.dumps({'say': 'Miro qué colecciones hay.', 'calls': [{'tool': 'list_collections'}]})
        if last.startswith('Lo ocurrido: Importé el contrato'):
            return json.dumps({'say': 'Listo: el contrato ya está en el componente.', 'calls': []})
        if 'importa el contrato' in talk.lower():      # the person gives the address (and maybe «etiqueta X»)
            if 'list_components:' in user:
                import re
                names = re.findall(r'^- (.+?) — ', user.split('list_components:', 1)[1], re.M)
                names.sort(key=lambda name: name.lower() not in talk.lower())      # the one the person named first
                url = re.search(r'https?://\S+', talk)
                tag = re.search(r'etiqueta (\w+)', talk)
                return json.dumps({'say': 'Importo el contrato en el primer componente.', 'calls': [
                    {'tool': 'import_contract', 'url': url.group(0) if url else 'ftp://mal', 'component': names[0] if names else 'x',
                     'tags': [tag.group(1)] if tag else []},
                    {'tool': 'import_contract', 'url': 'http://127.0.0.1:1/x', 'component': 'No existe'}]})
            return json.dumps({'say': 'Miro qué componentes hay.', 'calls': [{'tool': 'list_components'}]})
        if '## Resultados de herramientas' in user:
            return json.dumps({'say': 'Encontré la operación: apunto la petición a ella y compruebo el código.', 'calls': [
                {'tool': 'set_request', 'method': 'GET', 'url': '/datasets/:dataset_id', 'path_params': {'dataset_id': '1'}},
                {'tool': 'add_assertions', 'rules': [{'type': 'status', 'expected': 200}, {'type': 'inventada'}]},
                {'tool': 'send'}]})
        if 'Lo ocurrido: Envié la petición' in user:
            return json.dumps({'say': 'Con esa respuesta la petición queda como esperabas.', 'calls': []})
        return json.dumps({'say': 'Busco la operación en el contrato.', 'calls': [{'tool': 'find_operations', 'text': 'dataset'}]})
    if user.startswith('## Operación del contrato'):   # materialization.cases.propose
        return json.dumps({'cases': [
            {'name': 'Dataset que no existe', 'reason': 'Un id desconocido debe dar «no encontrado».', 'expected_status': 404,
             'path_params': {'dataset_id': 'no-existe'}, 'assertions': [{'type': 'json_exists', 'path': '$.error'}]},
            {'name': 'Id con caracteres extraños', 'reason': 'No debe fallar con un error del servidor.',
             'expected_status': 404, 'path_params': {'dataset_id': 'a b%'}},
            {'name': 'Igual que la base', 'reason': 'Repite la petición base.', 'expected_status': 200},
            {'name': 'Sin código', 'reason': 'Esta no trae un estado válido.', 'expected_status': 'abc'}]})
    if user.startswith('## Petición') and '## Respuesta' in user:   # materialization.assertions.propose
        return json.dumps({'rules': [
            {'type': 'status', 'expected': 200, 'reason': 'El servicio debe responder 200.'},
            {'type': 'json_equals', 'path': '$.status', 'expected': 'ok', 'reason': 'Indica que el servicio está sano.'},
            {'type': 'json_exists', 'path': '$.version', 'reason': 'Se espera que informe su versión.'},
            {'type': 'inventada', 'reason': 'Esta no es una regla válida.'}]})
    if 'Conversación:' in user:   # llm.judge_conversation (veredicto de una conversación de Chat)
        return json.dumps({'pass': True, 'reasoning': 'La conversación cumple con lo pedido en el criterio.'})
    if 'Objetivo de la conversación' in user or 'Conversación hasta ahora' in user:   # llm.suggest_next_turn
        return json.dumps({'text': '', 'option': None, 'done': True, 'collected': {}})
    return '**Qué pasó**\nLa respuesta no cumple lo esperado.\n\n**Causa más probable**\nCambio en el servicio.\n\n**Dónde corregir**\nEl handler.\n\n**Siguiente paso**\nReejecutar.'


class FakeLLM:
    def __init__(self, port=0, model='modelo-demo', required_key=None):
        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.server.requests, self.server.replies, self.server.status = [], [], 200
        self.server.model, self.server.required_key, self.server.default_reply = model, required_key, _default_reply
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server.server_port}'

    @property
    def requests(self):
        return self.server.requests

    def queue(self, *replies):
        self.server.replies.extend(replies)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 11434
    with FakeLLM(port) as fake:
        print('Modelo simulado en', fake.url, '(Ctrl+C para salir)')
        try:
            fake.thread.join()
        except KeyboardInterrupt:
            pass
