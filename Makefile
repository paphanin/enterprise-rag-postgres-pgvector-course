.PHONY: test check up seed search down clean

test:
	python -m unittest discover -s tests -v

check: test
	python -m compileall app tests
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
