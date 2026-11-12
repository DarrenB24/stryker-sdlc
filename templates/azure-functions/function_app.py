"""The Azure Functions entry point (Python v2 programming model). Shared infrastructure: features never edit it.

It loads every functions/<feature>.py and binds each handler they register to a real trigger: an HTTP route, a
Service Bus queue or a timer. Locally, runtime/local.py runs the same handlers without Azure.
"""
import json
from urllib.parse import urlparse

import azure.functions as func

from runtime import core
from runtime.azure import AzureServices

registry = core.load_features()
services = AzureServices()
# Entra ID sign-in is enforced by App Service authentication in front of the app (infra/main.bicep); handlers read
# the caller from the x-ms-client-principal header it adds.
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def _bind_http(handler: core.Handler):
    def run(req: func.HttpRequest) -> func.HttpResponse:
        status, headers, body = core.handle_http(handler, services, method=req.method, path=urlparse(req.url).path, params=dict(req.route_params),
                                                 query=dict(req.params), headers=dict(req.headers), raw=req.get_body())
        return func.HttpResponse(body=body, status_code=status, headers=headers)
    run.__name__ = handler.name
    app.function_name(name=handler.name)(app.route(route=handler.route, methods=[handler.method])(run))


def _bind_queue(handler: core.Handler):
    def run(msg: func.ServiceBusMessage) -> None:
        core.handle_message(handler, services, json.loads(msg.get_body() or b'null'), message_id=msg.message_id or '',
                            delivery_count=msg.delivery_count or 1)
    run.__name__ = handler.name
    app.function_name(name=handler.name)(
        app.service_bus_queue_trigger(arg_name='msg', queue_name=handler.queue, connection='ServiceBus')(run))


def _bind_timer(handler: core.Handler):
    def run(timer: func.TimerRequest) -> None:
        core.handle_timer(handler, services)
    run.__name__ = handler.name
    app.function_name(name=handler.name)(app.timer_trigger(schedule=handler.schedule, arg_name='timer', run_on_startup=False)(run))


for _handler in registry.handlers:
    {'http': _bind_http, 'queue': _bind_queue, 'timer': _bind_timer}[_handler.kind](_handler)
