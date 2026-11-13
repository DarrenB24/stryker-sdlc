"""codefacts.py reads what an imported codebase is exactly from its files: stack and versions, conventions, the team's
own instructions, routes, data, env vars and protected files, each with the file and line it came from."""
import json
from pathlib import Path
from workspace import codefacts


def write(root: Path, files: dict) -> Path:
    for path, body in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
    return root


def keys(items):
    return {i['key'] for i in items}


def test_an_express_app_with_prisma_and_jest(tmp_path):
    root = write(tmp_path, {
        'package.json': json.dumps({'name': 'shop', 'type': 'module', 'engines': {'node': '>=20'}, 'scripts': {'test': 'jest', 'lint': 'eslint .'},
                                    'dependencies': {'express': '^4.19.2', '@prisma/client': '^5.10.0', 'left-pad': '1.3.0'},
                                    'devDependencies': {'jest': '^29.7.0', 'eslint': '^9.0.0', 'typescript': '^5.4.0'}}, indent=2),
        'package-lock.json': '{}', '.nvmrc': '20.11.1\n', 'eslint.config.js': 'export default [];\n',
        'tsconfig.json': '{"compilerOptions": {"strict": true}}', '.env': 'SECRET=1\n', '.env.example': 'DATABASE_URL=\nPORT=3000\n',
        'src/server.ts': ("import express from 'express';\nconst app = express();\nconst router = express.Router();\n"
                          "app.get('/health', (q, r) => r.send('ok'));\nrouter.post('/api/orders', create);\nrouter.delete(`/api/orders/:id`, remove);\n"
                          "app.listen(process.env.PORT || 3000);\nconst db = process.env['DATABASE_URL'];\n"),
        'prisma/schema.prisma': 'model Order {\n  id Int @id\n}\nmodel Customer {\n  id Int @id\n}\n',
        'prisma/migrations/2024_init/migration.sql': 'CREATE TABLE "Order" (id int);\n',
        'src/__tests__/orders.test.ts': "app.get('/not-a-route-in-a-test', x);\n",
        '.github/workflows/ci.yml': 'on: push\n',
        'CLAUDE.md': '# Rules\nAlways use the repository pattern in src/repos.\n',
    })
    facts = codefacts.read(root, 'npm')
    stack = {f['key']: f for f in facts['stack']['items']}
    assert stack['dep:express']['version'] == '^4.19.2' and stack['dep:express']['path'] == 'package.json'
    assert '"express"' in (root / 'package.json').read_text().splitlines()[stack['dep:express']['line'] - 1], 'the cited line is the one that declares it'
    assert {'dep:@prisma/client', 'dep:jest', 'dep:eslint', 'dep:typescript', 'runtime:node', 'runtime:node-file', 'module:esm'} <= set(stack)
    assert 'dep:left-pad' not in stack and facts['stack']['dependency_count'] == 6, 'other libraries are counted, not listed'
    assert stack['runtime:node-file']['version'] == '20.11.1'
    conv = facts['conventions']
    assert {'lint:eslint', 'types:typescript'} <= keys(conv['items']) and conv['lint_command'] == 'npm run lint'
    assert next(i for i in conv['items'] if i['key'] == 'types:typescript')['strict']
    assert conv['test_names'][0][0] == '*.test.ts'
    routes = {(r['method'], r['path']): r for r in facts['interfaces']['routes']}
    assert set(routes) == {('GET', '/health'), ('POST', '/api/orders'), ('DELETE', '/api/orders/:id')}, 'routes in tests are not interfaces'
    assert routes[('POST', '/api/orders')]['file'] == 'src/server.ts' and routes[('POST', '/api/orders')]['line'] == 5
    assert {(d['kind'], d['name']) for d in facts['data']['items']} >= {('prisma model', 'Order'), ('prisma model', 'Customer'), ('table', 'Order')}
    assert [e['name'] for e in facts['env']] == ['DATABASE_URL', 'PORT']
    why = {p['path']: p['why'] for p in facts['protected']}
    assert set(why) == {'package-lock.json', '.env', 'prisma/migrations/2024_init/migration.sql', '.github/workflows/ci.yml'}
    assert facts['instructions'][0]['path'] == 'CLAUDE.md' and 'repository pattern' in facts['instructions'][0]['text']


def test_flask_fastapi_and_django_routes_models_and_settings(tmp_path):
    root = write(tmp_path, {
        'pyproject.toml': ('[project]\nname = "svc"\nrequires-python = ">=3.11"\ndependencies = ["Django>=5.0", "fastapi[all]==0.110.0", "SQLAlchemy~=2.0"]\n'
                           '[project.optional-dependencies]\ndev = ["pytest>=8"]\n[project.scripts]\nsvc-admin = "svc.cli:main"\n[tool.ruff]\nline-length = 100\n'),
        'requirements.txt': 'flask==3.0.2  # web\n-r other.txt\nrequests\n',
        'app.py': "from flask import Flask\napp = Flask(__name__)\n@app.route('/items', methods=['GET', 'POST'])\ndef items(): ...\n@app.route('/ping')\ndef ping(): ...\n",
        'api.py': "import os\nrouter = APIRouter()\n@router.get('/v1/users/{id}')\ndef user(id): ...\nKEY = os.environ.get('API_KEY')\nX = os.getenv('FEATURE_X')\n",
        'shop/urls.py': "urlpatterns = [path('orders/', views.orders), re_path(r'^legacy/$', views.legacy)]\n",
        'shop/models.py': 'from django.db import models\nclass Order(models.Model):\n    pass\n',
        'db.py': "class User(Base):\n    __tablename__ = 'users'\n",
        'tests/test_items.py': 'def test_ok():\n    assert True\n',
    })
    facts = codefacts.read(root)
    stack = {f['key']: f for f in facts['stack']['items']}
    assert stack['dep:django']['version'] == '>=5.0' and stack['dep:fastapi']['version'] == '==0.110.0' and stack['dep:flask']['path'] == 'requirements.txt'
    assert stack['dep:pytest']['kind'] == 'test' and stack['runtime:python']['version'] == '>=3.11' and 'dep:requests' not in stack
    assert 'lint:ruff' in keys(facts['conventions']['items']) and facts['conventions']['lint_command'] == 'ruff check .'
    routes = {(r['method'], r['path']) for r in facts['interfaces']['routes']}
    assert routes == {('GET', '/items'), ('POST', '/items'), ('GET', '/ping'), ('GET', '/v1/users/{id}'), ('ANY', '/orders/'), ('ANY', '/legacy/')}
    assert [c['name'] for c in facts['interfaces']['cli']] == ['svc-admin']
    assert {(d['kind'], d['name']) for d in facts['data']['items']} == {('Django model', 'Order'), ('SQLAlchemy table', 'users')}
    assert [e['name'] for e in facts['env']] == ['API_KEY', 'FEATURE_X']


def test_spring_go_nest_and_aspnet_routes(tmp_path):
    root = write(tmp_path, {
        'pom.xml': ('<project><parent><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-parent</artifactId><version>3.2.4</version></parent>'
                    '<properties><java.version>21</java.version></properties><dependencies>\n<dependency><groupId>org.springframework.boot</groupId>'
                    '<artifactId>spring-boot-starter-web</artifactId></dependency>\n</dependencies></project>'),
        'src/main/java/shop/OrderController.java': ('@RestController\n@RequestMapping("/api")\nclass OrderController {\n  @GetMapping("/orders")\n  List<Order> all() {}\n'
                                                    '  @PostMapping(value = "/orders")\n  Order add() {}\n}\n@Entity\npublic class Order {}\n'),
        'go.mod': 'module shop\n\ngo 1.22\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.1\n\tgolang.org/x/text v0.14.0\n)\n',
        'main.go': 'r := gin.Default()\nr.GET("/ping", ping)\nr.POST("/orders", add)\nhttp.HandleFunc("/legacy", old)\nport := os.Getenv("PORT")\n',
        'web/orders.controller.ts': "@Controller('orders')\nexport class OrdersController {\n  @Get()\n  all() {}\n  @Post(':id/refund')\n  refund() {}\n}\n",
        'Api/Api.csproj': '<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup>'
                          '<ItemGroup><PackageReference Include="Microsoft.EntityFrameworkCore.SqlServer" Version="8.0.0" /></ItemGroup></Project>',
        'Api/OrdersController.cs': '[Route("api/v2/orders")]\npublic class OrdersController {\n  [HttpGet]\n  public IActionResult All() {}\n  [HttpDelete("{id}")]\n  public void Remove() {}\n}\n',
    })
    facts = codefacts.read(root)
    stack = {f['key']: f for f in facts['stack']['items']}
    assert stack['dep:spring-boot-starter-web']['name'] == 'Spring Web' and stack['runtime:java']['version'] == '21'
    assert stack['dep:github.com/gin-gonic/gin']['version'] == 'v1.9.1' and stack['runtime:go']['version'] == '1.22'
    assert stack['runtime:dotnet']['version'] == 'net8.0' and 'dep:Microsoft.AspNetCore.App' in stack
    assert stack['dep:Microsoft.EntityFrameworkCore.SqlServer']['name'] == 'Entity Framework Core'
    routes = {(r['method'], r['path']) for r in facts['interfaces']['routes']}
    assert routes == {('GET', '/api/orders'), ('POST', '/api/orders'), ('GET', '/ping'), ('POST', '/orders'), ('ANY', '/legacy'),
                      ('GET', '/orders'), ('POST', '/orders/:id/refund'), ('GET', '/api/v2/orders'), ('DELETE', '/api/v2/orders/{id}')}
    assert ('entity', 'Order') in {(d['kind'], d['name']) for d in facts['data']['items']}


def test_the_node_scaffold_reads_as_what_it_is(tmp_path):
    root = Path(__file__).resolve().parents[2] / 'templates' / 'node-web'
    facts = codefacts.read(root)
    assert {'module:esm', 'test:node', 'runtime:node'} <= {f['key'] for f in facts['stack']['items']}
    routes = {(r['method'], r['path']) for r in facts['interfaces']['routes']}
    assert ('GET', '/api/health') in routes
    assert facts['conventions']['test_homes'][0][0] == 'tests/'


def test_examples_in_comments_are_not_read_as_code(tmp_path):
    root = write(tmp_path, {
        'lib/router.js': ("// A router.\n//   router.get('/api/items/:id', h)\n/* app.post('/api/old', h)\n   store.collection('ghosts') */\n"
                          "export const r = 1; const url = 'http://x/y'; app.get('/api/real', h);\n"),
        'app.py': "# @app.route('/commented')\n# os.getenv('NOT_READ')\n@app.route('/live')\ndef live(): ...\n",
        'schema.sql': '-- CREATE TABLE ghost (id int);\nCREATE TABLE real_table (id int);\n',
    })
    facts = codefacts.read(root)
    assert {(r['method'], r['path'], r['line']) for r in facts['interfaces']['routes']} == {('GET', '/api/real', 5), ('GET', '/live', 3)}
    assert [d['name'] for d in facts['data']['items']] == ['real_table'] and facts['env'] == []
