.PHONY: setup data api web test build up reset sync-skills weekly-on weekly-off weekly-now

setup:            ## Install Python and Node dependencies
	pip install -r api/requirements.txt
	cd web && npm install

data:             ## Generate the demo data set
	python data/generate.py demo_data
	python data/generate.py demo_data_tau --profile tau

api:              ## Run the API on :8000 (serves web/dist if built)
	cd api && uvicorn app.main:app --reload --port 8000

web:              ## Run the web app dev server on :5173 (proxies /api to :8000)
	cd web && npm run dev

test:             ## Run the end-to-end tests
	cd api && LAB_DATA_DIR=../var-test python -m pytest -q tests && rm -rf ../var-test
	cd api && LAB_PROFILE=tau LAB_DATA_DIR=../var-test-tau python -m pytest -q tests_tau && rm -rf ../var-test-tau

build:            ## Build the web app into web/dist
	cd web && npm run build

up:               ## Run everything in Docker
	docker compose up --build

reset:            ## Clear Site B and decisions, reload Site A
	curl -s -X POST localhost:8000/api/demo/reset > /dev/null && echo "Demo reset"

sync-skills:      ## Copy the one skill client into every skill folder
	for d in openclaw/skills/*/scripts; do cp openclaw/tools/lablinker.py $$d/lablinker.py; done

weekly-on:        ## Install the weekly update job in OpenClaw's scheduler (Mondays 08:00, draft waits for approval)
	scripts/weekly_update.sh install

weekly-off:       ## Remove the weekly update job
	scripts/weekly_update.sh remove

weekly-now:       ## Run the weekly update job once, now
	scripts/weekly_update.sh run-now
