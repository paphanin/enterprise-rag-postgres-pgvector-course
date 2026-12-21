PYTHON ?= python3
.PHONY: test check up seed search down clean integration recovery smoke smoke-phase1 eval-fixture eval-real load preflight bench-phase1 bench-phase2 smoke-phase2 bench-phase3 smoke-phase3 bench-5090 demo-up demo-down

test:
	$(PYTHON) -m unittest discover -s tests -v

check: test
	$(PYTHON) -m compileall -q app tests bench scripts
	docker compose config --quiet

up:
	docker compose up --build -d

seed:
	docker compose exec api python -m app.cli seed

search:
	docker compose exec api python -m app.cli search "How do I reset my password?"

down:
	docker compose down

clean:
	docker compose down -v

integration smoke smoke-phase1:
	$(PYTHON) tests/integration/stack.py --suite integration

recovery:
	$(PYTHON) tests/integration/stack.py --suite all

preflight:
	$(PYTHON) -m bench.phase1 --preflight

eval-fixture:
	$(PYTHON) -m unittest discover -s tests -p test_quality.py -v

bench-phase1 eval-real load:
	$(PYTHON) -m bench.phase1

bench-phase2:
	$(PYTHON) -m bench.phase2 --phase1 "$(P1_RUN)"

smoke-phase2: test smoke-phase1

bench-phase3:
	$(PYTHON) -m bench.phase3 --phase1 "$(P1_RUN)" --phase2 "$(P2_RUN)"

bench-5090:
	$(PYTHON) -m bench.all_phases $(if $(P1_RUN),--phase1 "$(P1_RUN)") $(if $(P2_RUN),--phase2 "$(P2_RUN)") $(if $(P3_RUN),--phase3 "$(P3_RUN)")

smoke-phase3: test smoke-phase1

demo-up:
	$(PYTHON) scripts/demo.py up

demo-down:
	$(PYTHON) scripts/demo.py down
