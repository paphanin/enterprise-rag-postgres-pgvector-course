"""Exercise the real local gateway outside every timed comparison."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import re
from threading import Barrier
from time import perf_counter

from bench.fixtures import cases, TENANTS
from bench.generation_load import Full
from bench.load import connect
from scripts.demo import check, request, wait_for


def cancelled(lab):
    status, text = request(lab.port, "/metrics", token=lab.env["METRICS_TOKEN"])
    check(status == 200, "private metrics unavailable")
    value = re.search(r'rag_answer_results_total\{status="cancelled"\} ([^\n]+)', text)
    return int(float(value[1])) if value else 0


def verify(lab, p2, arm):
    lab.run.step("authentication, disconnect, overload, generator outage and restart")
    lab.upstream(p2, arm)
    case = cases("dev")[0]
    tenant = str(case.tenant_id)
    token = lab.tokens[tenant]
    body = dict(tenant_id=tenant, question=case.query, stream=False)
    search = dict(tenant_id=tenant, query=case.query, limit=5)
    other = next(str(t) for t in TENANTS if str(t) != tenant)
    record = {}
    anonymous = request(lab.port, "/answer", body)[0]
    mismatch = request(lab.port, "/answer", body, lab.tokens[other])[0]
    check((anonymous, mismatch) == (401, 403), "tenant authorization failure")
    record.update(anonymous=anonymous, wrong_tenant=mismatch)

    def ok():
        code, result = request(lab.port, "/answer", body, token, timeout=50)
        return code == 200 and result["status"] in ("answered", "abstained")

    check(ok(), "no working answer control")
    before = cancelled(lab)
    client = connect(lab.url, 45)
    wire, headers = Full(lab.tokens).prepare(case)
    client.request("POST", "/answer", wire, {"Content-Type": "application/json", **headers})
    with client.getresponse() as response:
        check(response.status == 200 and response.readline().strip() == b"event: delta",
              "expected provisional data")
        client.close()
    wait_for(lambda: cancelled(lab) > before, 10)
    record["observed_cancellations"] = cancelled(lab) - before
    check(ok(), "post-cancellation recovery")

    barrier = Barrier(40, timeout=30)

    def simultaneous(_):
        barrier.wait()
        return request(lab.port, "/answer", body, token, timeout=50)[0]

    start = perf_counter()
    with ThreadPoolExecutor(40) as pool:
        statuses = Counter(pool.map(simultaneous, range(40)))
    record.update(overload_status=statuses, overload_s=perf_counter() - start)
    check(statuses[503] and statuses[200] and set(statuses) <= {200, 503, 504},
          "unbounded overload")
    check(ok(), "overload recovery")
    sequences = lab.sequences
    lab.stop_engine()
    start = perf_counter()
    code, _ = request(lab.port, "/answer", body, token, timeout=12)
    record.update(outage_status=code, outage_response_s=perf_counter() - start)
    status, data = request(lab.port, "/search", search, token)
    check(code in (503, 504) and status == 200 and len(data["results"]) == 5,
          "generator failure affected search")
    record["search_during_outage"] = status
    start = perf_counter()
    lab.engine(sequences)
    wait_for(ok, 60)
    record["generator_recovery_s"] = perf_counter() - start
    record["post_recovery"] = True
    lab.run.save("faults", record)
    lab.run.checks["recovery"] = True
