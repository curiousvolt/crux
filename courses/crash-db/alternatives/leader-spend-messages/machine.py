"""The data each member builds from the committed log."""


class Machine:
    def __init__(self):
        self.data = {}
        self.latest = {}  # client -> (seq, answer) of its latest request

    def apply(self, command):
        """Run one command once and return its answer."""
        seq, answer = self.latest.get(command["client"], (0, None))
        if command["seq"] <= seq:
            return answer
        answer = self.run(command["op"], command["key"], command["value"])
        self.latest[command["client"]] = (command["seq"], answer)
        return answer

    def run(self, op, key, value):
        if op == "SET":
            self.data[key] = value
        elif op == "DEL":
            self.data.pop(key, None)
        elif op == "ADD":
            self.data[key] = str(int(self.data.get(key, "0")) + int(value))
            return self.data[key]
        elif op == "GET":
            return self.data.get(key)
        return None
