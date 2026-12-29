## The situation

A trading desk has 50 screens, and all of them subscribe to the same topic. Your broker runs on a small computer next to the switch. It has 16 MB for messages that wait, and one topic may use half of that: **8 MB**.

Two kinds of message go to the screens. In the morning, 30 full price lists of 32,000 bytes. During the day, price changes of 24 bytes. After a short network pause, 1,000 of these wait for every screen.

The broker has one thread. While it hands bytes to the operating system, it serves nobody else. On our Linux test machine, one `send` of a small message took about 1 microsecond. The desk gives the broker 2.5 milliseconds of such calls to bring all screens up to date. That is 2,500 calls, or **50 for each screen**.

## The idea

When a client publishes, the broker sends the message to every client that subscribed to the topic. One message becomes many. This is called **fan-out**.

A client may not be ready to take its message. On a non-blocking socket, `send` can take a part of the bytes, or none. So every client has an **outbox**: what it still has to get, and how much of that is already sent.

Usually the outboxes are empty. They fill when the network stops for a moment, and then all 50 fill at once, with the same messages.

## The decision

A message waits for 50 clients. What lies in their outboxes?

- **Pointers to one copy.** Store the message once. Each outbox holds a pointer, and the message goes away when the last client has it. You pay for a pointer and some bookkeeping for every message and client, and for calls to the heap. To send many small messages in one call, you first have to put them together.
- **Copy the small ones, share the large ones.** Small messages are copied into a block of bytes that belongs to one client and is ready to send. Large ones are stored once. You pay with more bytes for each small message, and an outbox now holds two kinds of things.

**Shortcuts that fail:** copying every message into every outbox; and storing each message once, but sending each one with a call of its own.

## The floor

Two materials: bytes in memory, and calls to the operating system.

- **Bytes.** Whatever you build, how often must the payload of a waiting message be in memory? Work it out for the 30 lists, and for the 1,000 price changes.
- **Calls.** If 1,000 small messages wait for one client, what is the smallest number of `send` calls that can hand them over?

Now predict. For your design, write down everything that is stored for one small message and one client: the frame, the pointer, the count of its users, and what a container adds. Multiply by 1,000 and 50, and compare with the 24 bytes you started from.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Memory while 30 large messages wait for 50 clients | 8 MB | the small computer |
| Memory while 1,000 small messages wait for 50 clients | 8 MB | the same computer |
| `send` calls for each client, 1,000 small messages | 50 | everyone else, who waits while the broker calls |
| Calls to `new` for each small message | none | nobody has set one yet |

The last number is shown without a limit. A call to the heap is usually quick and sometimes slow (stage 1), and you decide what that is worth here.

**Question the requirement.** Why does each screen get 1,000 price changes after a pause? If the screens need only the newest price of each product, which cost disappears, and who has to know what is in a message?

## Your task

Extend `serve PORT`:

1. A `P` frame becomes an `M` frame with the same topic and payload, for every client subscribed to the topic. That includes the sender, if it is subscribed. With no subscribers, it is dropped.
2. Messages of one publisher reach each subscriber in the order in which the broker received them, and each one once.
3. `S` twice is the same as `S` once. `U` stops delivery. A `U` without an `S` before it is harmless.
4. A client that disconnects is removed from every topic, and the broker keeps running.
5. What a `send` does not take stays in the outbox, and goes out from the right byte when the socket has room. Add a client to the write set of `select` only while something waits for it.
6. Everything from stage 9 still works.

The layout of `M` is that of `P`: publishing `hi` to `a` gives `05 00 00 00 4d 61 00 68 69`.

You need two tables: the topics of each client, and the clients of each topic. Before you write them, decide how they stay in agreement. What must happen in both when a client leaves? May that happen while you walk through the subscribers of a topic? And does a client object keep its address while a table points to it?

## How it is tested

The test compiles `main.cpp`, and only that, so other code goes into headers:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> main.cpp -o .build/bus.exe -lws2_32
```

Several clients subscribe, publish, leave and come back, and the test compares every `M` frame.

For the costs it compiles your program a second time, together with code that counts calls to `new`, `send` and `WSASend`. In that program the sockets of 50 clients look full until all messages are published. Then they open, and every client must get everything. Memory from `malloc` is not seen, and neither is what the operating system holds.

## Measure it, then break it

Run the tests and compare with your prediction. Then build the other kind of outbox and run again. The record needs the costs of both.

**Delete.** All 50 clients wait for the same messages in the same order, and you keep 50 lists that say so. What could you store once for the topic, and what would be left for each client?

**Break it.** Let 49 clients read on, and one stop. What does each of your designs hold now? Then give every client a topic of its own. Which of them still saves memory?

## How real systems decide

- **NATS** copies each message into the outbox of every client. The outbox is made of blocks of 512, 4,096 or 65,536 bytes, and a message first fills up the last block, so many small ones leave together ([client.go](https://github.com/nats-io/nats-server/blob/main/server/client.go), `queueOutbound`). With 50 clients on one topic, it holds 50 copies.
- **ZeroMQ** decides by size. A message object has 64 bytes, and what fits inside, 33 bytes on a 64-bit machine, is copied. A larger message is stored once with a count of its users ([msg.hpp](https://github.com/zeromq/libzmq/blob/master/src/msg.hpp), `max_vsm_size`). Before a send, it collects messages into a batch, of 8,192 bytes by default ([stream_engine_base.cpp](https://github.com/zeromq/libzmq/blob/master/src/stream_engine_base.cpp), [options.cpp](https://github.com/zeromq/libzmq/blob/master/src/options.cpp)).

## Common mistakes

- Calling `send` once and forgetting the bytes that it did not take.
- Adding a client to a topic twice after a second `S`.
- Leaving a closed client in the list of a topic, and then sending to freed memory.
- Removing a client from a list while a loop walks through it.
- Freeing a shared message while one client has received only half of it.

## Explain it back

1. How many times the floor did each design hold, for large and for small messages? What are the extra bytes?
2. At which message size do your two designs cost the same memory? Work it out from what you store.
3. What changes in your answer when a topic has two subscribers and not 50?
4. Why does the order of one publisher's messages survive in a broker with one thread? What could break it?
