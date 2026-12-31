"""Report timing and sizes only, without classifying datagram contents."""
import json


def measure(startup, travel, bridge, packets, adjusted):
    """Align the first save request, item completion and teardown per admission."""
    by_admission = {}
    for row in startup:
        event = row.get("save_first")
        if event:
            times = by_admission.setdefault(row["admission"], {})
            times.setdefault(event, adjusted(row["hook_wall"]))
    for row in travel:
        if row.get("event") == "leaving" and row.get("method") in ("Destroyed", "Logout"):
            times = by_admission.get(row.get("admission"))
            if times is not None:
                times.setdefault(row["method"], adjusted(row["hook_wall"]))
    for number, times in sorted(by_admission.items()):
        start = times.get("ClientApplySaveGame")
        destroy = times.get("Destroyed")
        done = times.get("ServerItemSaveGameDataCompleted")
        complete = done is not None and (destroy is None or done < destroy)
        stop = done if complete else destroy
        if start is None or stop is None or stop < start:
            yield dict(admission=number, status="incomplete_trace")
            continue
        sizes = [size for t, direction, size in packets if start <= t <= stop and direction == "to"]
        result = dict(admission=number, status="items_completed" if complete else "destroyed_first",
                      seconds=round(stop - start, 4), client_count=len(sizes),
                      client_max=max(sizes, default=None),
                      client_764_768=sum(764 <= n <= 768 for n in sizes))
        if destroy is not None:
            if "Logout" in times:
                result["logout_ms"] = round((times["Logout"] - destroy) * 1000, 2)
            bounds = [row for row in bridge if row.get("event") == "socket_end"
                      and row.get("number") == number]
            if len(bounds) == 1 and bounds[0].get("last_seen_start_ns") is not None:
                result["port_close_ms"] = [
                    round((bounds[0][key] / 1e9 - destroy) * 1000, 2)
                    for key in ("last_seen_start_ns", "absent_end_ns")
                ]
        yield result


if __name__ == "__main__":
    # Run inside a single private experiment directory. No raw fields in output.
    from timeline import srv, tr, br, net, adjusted
    for aggregate in measure(srv, tr, br, net, adjusted):
        print(json.dumps(aggregate, sort_keys=True))
