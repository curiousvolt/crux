## The situation

The small computer from stage 10 has **16 MB** for messages that wait. If the broker takes more, the system stops it, and no screen gets a price. There are 60 clients now, and each receives up to 2 MB a second. Three things happen:

- **One laptop moves** to another Wi-Fi access point and is silent for 2 seconds. It must not be cut off, so it has to survive being **4 MB** behind.
- **The switch restarts,** and all 60 clients stop reading at the same moment. The broker must stay within its 16 MB.
- **A short pause.** One client has been silent for some time and is 7.5 MB behind. Now 40 others stop for a tenth of a second. A client that is cut off must connect again and load everything, so the desk accepts that for **one in ten: 4 clients**.

## The idea

When a client stops reading, the buffers of the operating system fill first, on both sides. Then `send` takes no more bytes, and the outbox grows.

With a blocking socket the broker would now wait inside `send`, and one silent client would stop everybody. With a non-blocking socket it goes on, but the outbox grows until the memory is gone. So at some point the broker must **cut off** a client: throw away what waits for it, tell it so, and close the connection.

This broker never skips a message for a client that stays. So cutting one off is the only way to get memory back, and the question is who has to go.

## The decision

- **One budget for all, and the one furthest behind goes.** As long as there is memory, nobody is cut off. When the budget is used up, the client with the most bytes waiting has to leave. A single silent client may use all of it, and the memory is found only at the moment when somebody else needs it.
- **A limit that shrinks.** No client may have more waiting than is still free. When little waits, the limit is high. As the memory fills, the limit falls, and the client that is far behind goes early. Room is left for the next one, and a single client gets less. The test shows what is held, and what is free at that moment is yours to work out.

**Shortcuts that fail:** the same fixed limit for every client, whether it is low or high; and one budget for all, but looking for the client to cut only among the subscribers of the message that did not fit.

## The floor

The material is memory, and every byte that waits must be somewhere.

- **Bytes held.** A client that survives being 4 MB behind costs how much memory, at least?
- **A fixed limit.** If one client must survive 4 MB, how much can 60 clients hold together under the same rule? Compare that with 16 MB before you write any code.
- **Clients cut off.** Add up what waits in the short pause: 7.5 MB for one client, and 26 messages of 8 KB for each of the 40. How many clients must any design cut off?

Then predict, for your rule: how far behind can one client be, how much does the broker hold when all 60 stop, and who is cut off in the short pause?

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Pause that one client survives | at least 4 MB | the laptop that changes its access point |
| Memory while one client is silent for good | 16 MB | the computer |
| Memory while 60 clients pause | 16 MB | the same computer |
| Clients cut off in a short pause of 40 | 4 | the desk, where each one has to load everything again |

A MB is 1,048,576 bytes here.

**Question the requirement.** The 4 MB come from 2 seconds of a feed of 2 MB a second. What could the laptop do when it comes back, so that the broker need not keep anything for it? What would the broker have to store for that, and for how long?

## Your task

Extend `serve PORT`:

1. One thread runs the broker, and all sockets are non-blocking. A second thread that only watches standard input is allowed.
2. When your rule says that a client has to go, throw away what waits for it, send it an `E` frame with the text `slow` as well as you can, and close the connection. The other clients notice nothing.
3. A client that reads all the time gets every message, in order, however many others are silent.
4. While hardly any memory is used, a client that is less than 1 MB behind is not cut off.
5. A client that never reads is cut off at some point.
6. A client that was not cut off gets everything when it reads again.
7. All earlier stages still work.

Keep the stream readable to the end. If half of a frame is already sent when you cut the client off, what has to follow before the `E`? And if you close the socket right after the `E`, Windows may reset the connection, and the client never sees it (stage 9).

Decide what "bytes that wait" means in your program. If 60 outboxes point to one message, how much memory does that take, and how much do you get back when you cut off one of the 60?

## How it is tested

The test compiles `main.cpp` as before. Clients that never read are connected next to one that always reads, and 24 MB go through the topic. The reader must get every message, and the silent ones must be cut off.

For the costs, the test uses the same counting program as in stage 10. The sockets of chosen clients look full, except for an `E` frame. So the numbers do not depend on how much the operating system can hold. It plays the three cases, with messages of 8 KB, and adds up what your program holds from `new`. In the first case it publishes until the client is cut off. In the second, each of the 60 has a topic of its own, and half a MB goes to each. So no two of them can share a message.

The bytes that the operating system holds for each connection are not counted, and in a real machine they come on top.

## Measure it, then break it

Run the tests and compare with your prediction. How many bytes does your broker hold for each byte that waits?

Then build the other rule and run again. The record needs the costs of both.

**Delete.** Your broker keeps old messages for a client that is away. Which of them would a price screen throw away unread? Look at your rule from stage 8. Could the outbox use it, and whom would you then still have to cut off?

**Break it.** Publish messages with an empty payload to a silent client. How many bytes does your program really hold when it thinks that its budget is used up? Find the message size at which it passes 16 MB.

## How real systems decide

- **Redis** has both kinds of rule. Each class of clients has a fixed limit: for publish and subscribe, 32 MB at once, or 8 MB for longer than 60 seconds. And `maxmemory-clients`, off by default, sets one budget for all clients. When it is reached, the connections that use the most memory are closed first ([redis.conf](https://raw.githubusercontent.com/redis/redis/unstable/redis.conf)).
- **NATS** has a fixed limit of 64 MB for each client, and also closes a connection whose writes do not finish within 10 seconds ([const.go](https://github.com/nats-io/nats-server/blob/main/server/const.go), [slow consumers](https://github.com/nats-io/nats.docs/blob/master/running-a-nats-service/nats_admin/slow_consumers.md)). With 60 clients that is 3.75 GB in the worst case, which suits a server and not your small computer.
- **ZeroMQ** does not cut anybody off. When the queue of a subscriber is full, it drops messages for that subscriber until there is room ([zmq_socket](https://github.com/zeromq/libzmq/blob/master/doc/zmq_socket.adoc)).

## Common mistakes

- A blocking `send` anywhere. One call then stops everyone.
- Treating `WSAEWOULDBLOCK`, or a `send` that takes only a part, as an error.
- Cutting a frame in half and sending `E` in the middle of it.
- Removing a client from the list of a topic while the message is still being handed out.
- Keeping a client in the write set of `select` when nothing waits for it. The loop then runs without a pause.

## Explain it back

1. How far behind could one client be under each of your rules, and how much memory was left for the others at that moment?
2. Why can no fixed limit pass here, whatever its size?
3. A client on a busy topic and one on a quiet topic are both silent. Who is cut off first under your rule, and is that fair?
4. The computer gets 160 MB. Which of the four limits stops mattering, and which design would you then choose?
