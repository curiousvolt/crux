The stages are done when their tests pass. These ideas go past what the tests can check. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, try it, and write down what you measured.

## A real network

Your members already run as separate programs, but their messages travel as lines through the test harness or `cluster.py`. Give them real sockets instead, put them on separate machines, and kill and restart them at random. This is what [Jepsen](https://jepsen.io) does to real databases; read one of its reports, for example on etcd, to see how bugs are found. Judge the results with a linearizability checker such as [Porcupine](https://github.com/anishathalye/porcupine), the same idea the stage 14 test uses.

## Real power cuts

The tests pretend that a crash loses everything not synced. A real disk can also reorder writes or tear a sector. Tools such as [ALICE](https://github.com/madthanu/alice) record the writes a program makes and try every order a crash could leave behind. On Linux, `dm-log-writes` does something similar.

## Snapshots for followers that fall far behind

Your log keeps growing on the followers. Raft's InstallSnapshot message (section 7 of the paper) lets a leader send its compacted state instead.

## Compare with real systems

Measure your write speed against [etcd](https://github.com/etcd-io/etcd), which uses Raft, on the same machine. Expect to be slower: the interesting part is explaining by how much, and where the time goes.

## Where to run a cluster for free

Three processes on your laptop are enough to start. For separate machines, try WSL2 next to Windows, three containers with Docker, or the free tier of a cloud provider. Check the current terms before you sign up.
