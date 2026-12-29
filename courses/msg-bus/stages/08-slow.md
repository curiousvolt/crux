## The situation

A trader watches prices on a screen. Your bus publishes **10,000 prices a second** on one topic, and the screen reads them from its ring of 64 KiB. That is room for about a tenth of a second. Sometimes the screen is too slow:

- **A short pause.** It redraws for 0.14 seconds, and 1,400 prices come in. The chart needs every second price to look right, so at most **700** may be lost.
- **A long pause.** Somebody drags the window for 2 seconds, and 20,000 prices come in. After that the trader looks at the screen and acts. A price older than 0.2 seconds is dangerous, and that is **2,000 messages**.
- **An old laptop** reads four prices in the time in which five are published, all day long.

The publisher must never wait. One stuck screen would stop every other one.

## The idea

A full ring means that something must be lost. The Broadcast of stage 6 made the publisher wait instead, which is right for bank transfers and wrong here. A ring that grows only moves the problem: a screen that never comes back would take all the memory.

So you cannot choose whether to lose something, only what. Two things matter to the screen. How much is missing? And how old is the first price that it sees when it comes back? The messages are the clock here: if the newest is number 20,000 and you read number 19,000, it is 1,000 messages old.

Lost messages leave a **hole** in the stream. After each hole the screen asks for a full list of all prices, because it cannot know what it missed.

## The decision

A subscriber's ring is full, and a new message comes. What goes?

- **Just enough of the oldest.** Throw away old messages, one at a time, until the new one fits. As few as possible are lost. A reader that is always too slow always reads the oldest messages of a full ring, and finds small holes again and again.
- **A large part of the oldest at once.** Jump ahead: throw away, for example, half of what waits. The reader is nearer to the present and finds few, large holes. Messages are lost that still had room.

**Shortcuts that fail:** refusing the new message, which is the easiest to write; emptying the whole ring; and refusing the new message while the reader skips ahead by itself when it comes back.

## The floor

The material is room in the ring. A message of 56 bytes needs at least 56 bytes.

- **Lost in the short pause.** How many such messages fit into 64 KiB if you store nothing else? How many of the 1,400 must be lost in any design?
- **Age.** What is the youngest message a reader could find, and what would it cost to give it that one?
- **Holes.** The laptop reads four of five, so messages must be lost. How few holes can that make?

You also store a length for each message. Work out how many messages your ring really holds. Then predict, for your rule, the messages lost in the short pause and the age after the long one.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Lost in a pause of 1,400 messages | 700 | the chart, which needs every second price |
| Age of the first message after a pause of 20,000 | 2,000 messages | the trader, for whom a price of 0.2 seconds ago is the limit |
| Average age on the slow laptop | 2,000 messages | the same trader |
| Holes on the slow laptop | none | nobody has set one yet |

The test prints the holes without a limit. Each one costs a full list of prices, and you decide what that is worth.

**Question the requirement.** The first limit belongs to the chart and the second to the trader. What if each of them had a subscriber of its own? Would you still want one rule for both?

## Your task

Extend `Bus` from stage 7:

```cpp
std::uint64_t Subscriber::dropped() const;  // messages this subscriber has lost
```

1. `publish` never waits for a reader. It may throw old messages away, but it does not repeat a step until somebody else has done something.
2. While a subscriber's ring has room, nothing is lost for it.
3. When there is no room, your rule decides. Every valid message on its topic ends in exactly one of two ways: the subscriber receives it, or `dropped()` counts it. After a reader has read all that is left, received plus dropped is the number published.
4. `publish` returns how many subscribers' rings took the message. If it is thrown away later, that does not change the number.
5. Messages arrive complete, in order, and at most once.
6. A message larger than the whole ring can never fit. It counts as lost and not as taken.
7. Subscribers do not affect each other. An invalid topic or a payload over 65,536 bytes changes nobody's `dropped()`.

If your publisher throws old messages away, two threads move the reading position. Before you write that, answer these questions on paper. What does the reader hold if the publisher writes over a message while it is being copied? How can the reader find out before it hands the copy on? Which operation from stage 5 lets exactly one of two threads take something?

## How it is tested

The test compiles a program that includes your `bus.hpp`, with the same command as in stage 7.

It first checks the rules, with readers that never read, read now and then, or run on their own thread while a million messages go by. Then it measures the three cases of the situation on `Bus(65536)` with messages of 56 bytes. These runs use one thread and count messages, so they give the same numbers on every machine.

One gap: bytes that one thread writes while another reads them must be atomic, or the program has a data race. On x86 the test will often not notice. Hold the payload in atomic words, or be able to say why you do not need them.

## Measure it, then break it

Run the tests and compare with your prediction. Then change the rule, not only its number, and run again. The record needs the costs of two designs.

**Delete.** On the slow laptop your publisher copies messages into the ring that nobody will read. What would have to be known before the copy to leave it out, and who knows it?

**Break it.** Find the length of a pause for which your two designs lose the same number of messages, and one for which the difference is largest. Then make the ring four times as large. Which of your numbers get better, and which one gets worse?

## How real systems decide

- **ZeroMQ**'s publishing socket refuses the new message for a subscriber whose queue is full, and never blocks ([zmq_socket](https://github.com/zeromq/libzmq/blob/master/doc/zmq_socket.adoc), `ZMQ_PUB`). With `ZMQ_CONFLATE`, a socket keeps only the last message ([zmq_setsockopt](https://github.com/zeromq/libzmq/blob/master/doc/zmq_setsockopt.adoc)). That is right when only the newest value matters, and it cannot draw a chart.
- **Agrona**, the library under the Aeron message system, has a broadcast buffer whose sender never looks at its readers. A reader that was overtaken notices it and jumps to the latest message ([BroadcastReceiver](https://github.com/aeron-io/agrona/blob/master/agrona/src/main/java/org/agrona/concurrent/broadcast/BroadcastReceiver.java)).
- **The NATS client** drops messages when too many wait for a subscription, by default 65,536 in its guide, and leaves it to the application to notice ([slow consumers](https://github.com/nats-io/nats.docs/blob/master/running-a-nats-service/nats_admin/slow_consumers.md)).

## Common mistakes

- Writing the length and then finding that the payload does not fit.
- Trying again in `publish` until there is room. That is waiting.
- Counting a lost message twice, or counting one that the reader took at the last moment.
- Leaving the loop over the subscribers when one ring is full, so the others miss the message.
- A plain integer for `dropped()`, which two threads use.

## Explain it back

1. How far above the floor was each design in the short pause? Where did the extra messages go?
2. Why is refusing the new message good enough for the short pause and useless after the long one?
3. Every hole costs the server a list of 32,000 bytes. Which design do you choose for a thousand slow laptops, and what do the traders give up?
4. The reader and the publisher want the same old message at the same moment. Walk through both outcomes.
