# Server-Sent Events notes

Server-Sent Events (SSE) let a server send updates over an open HTTP response
with the `text/event-stream` content type. Browsers receive those updates
through the built-in `EventSource` API.

In Kotiki, the Go hub serves the stream and FastAPI relays it to the browser
using `StreamingResponse`. The browser listens on `/api/events/field` for board
updates and fetches `/api/field` when an event arrives. On reconnect, the relay
forwards `Last-Event-ID` so the hub can replay buffered events or request a new
snapshot. See [ADR 0026](adr/0026-relay-broadcast-events-through-the-game-api.md).

## PHP and Ruby framework options

- **Laravel** provides `response()->eventStream()` for yielding SSE messages
  from a route. [Laravel HTTP responses](https://laravel.com/docs/responses#event-streams)
- **Symfony** provides `EventStreamResponse` and `ServerEvent` in
  HttpFoundation. Its Mercure integration uses a separate SSE hub for fan-out,
  authorization, and replay. [HttpFoundation](https://symfony.com/doc/current/components/http_foundation.html#streaming-server-sent-events), [Mercure](https://symfony.com/doc/current/mercure.html)
- **Yii 2** can send application-formatted SSE frames via
  `yii\web\Response::$stream` with the `text/event-stream` header.
  [Yii 2 response API](https://www.yiiframework.com/doc/api/2.0/yii-web-response#$stream-detail)
- **Yii 3** can return a streaming PSR-7 response with the `text/event-stream`
  header. The app formats the frames and uses an emitter that flushes output
  as events arrive. [Yii 3 response guide](https://yiisoft.github.io/docs/guide/runtime/response.html)
- **Ruby on Rails** provides `ActionController::Live` and its `SSE` helper
  for formatting and writing events to the response stream.
  [Rails SSE API](https://api.rubyonrails.org/classes/ActionController/Live/SSE.html)
- **Sinatra** provides `stream` and `stream(:keep_open)` for streaming
  application-formatted SSE frames on a compatible web server.
  [Sinatra streaming responses](https://github.com/sinatra/sinatra#streaming-responses)
