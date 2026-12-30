# team-2 | Ticket Triage Service

An automated machine learning service that reads customer support tickets and predicts the appropriate **queue** (e.g., Billing, IT Support, Returns) and **priority**, complete with a confidence score. 

This project was built under strict hackathon constraints: no LLMs, local CPU training, robust API input handling, and a strict separation of concerns via Docker.

## 🏗️ Architecture

Docker Compose runs PostgreSQL and four application services:

1. **Trainer (`src/train.py`):** Reads the dataset, trains a TF-IDF + Logistic Regression model on the first 80% of the data (English only), saves the model to a shared volume, and exits.
2. **API (`src/serve.py`):** A long-running FastAPI server that loads the trained model from the shared volume and exposes a `POST /predict` endpoint. It degrades gracefully, survives hostile input, and logs predictions to a local PostgreSQL database.
3. **Evaluator (`src/evaluate.py`):** Waits for the API to be healthy, scores the 20% held-out test tickets, and writes accuracy and macro F1 to `/models/metrics.json`.
4. **Frontend (`frontend/`):** Serves the React app with Nginx and forwards its API requests to FastAPI inside Compose.

```text
        +--------------------------+
        |  shared volume: /models  |
        +----+----------------^----+
   writes |                   | reads
   +------v-----------+  +-----+------------+
./data -> (1) trainer |  |  (2) api         | <- POST /predict
(mounted) runs once,  |  |  long-running    | -> {queue, priority, confidence}
          then exits  |  |  HTTP service    |
   +------------------+  +-----^------------+
                              | waits until healthy
                        +-----+------------+
                        | (3) evaluator    | -> metrics.json
                        | runs once        |
                        +------------------+
```

## 🚀 How to Run

1. **Open the repository directory in your terminal:**
   ```bash
   cd Ticket-Triage-System
   ```

2. **Provide the dataset:**
   Place the required `tickets.csv` file into the `data/` directory. (Note: `data/` is `.gitignore`d to prevent committing large datasets).

3. **Run the full system:**
   A single command builds the images, starts the database, trains the model, launches the API, and evaluates the results:
   ```bash
   docker compose up --build -d
   ```

4. **Open the frontend** at [http://localhost:8080](http://localhost:8080) once training finishes. The [interactive API docs](http://localhost:8000/docs) are also available.

If you have a PostgreSQL volume from an earlier version, update the local database password before starting the full stack so the API can keep using the existing tickets:

```bash
docker compose up -d db
docker compose exec db psql -U postgres -d tickets -c "ALTER ROLE postgres PASSWORD 'tickets-local';"
```

## Frontend development

See the [React development guide and ticket review API contract](frontend/README.md).

## Docker Hub

1. In [Docker Hub](https://hub.docker.com/repositories), create `ticket-triage-backend` and `ticket-triage-frontend` under your Docker Hub username.
2. In Docker Hub, go to **Account settings → Personal access tokens**. Generate a token with **Repo Read & Write** permission.
3. In GitHub, go to **Settings → Secrets and variables → Actions**. Add `DOCKERHUB_TOKEN` as a repository **secret** and `DOCKERHUB_USERNAME` as a repository **variable**.
4. Push to `main` or run **Actions → Docker images → Run workflow** on `main`. The workflow publishes both images with the same `sha-<commit>` tag. Pull requests build the images for verification.

To run the published images, put the dataset at `data/tickets.csv` and run these commands from the repo root in PowerShell. Replace the username and tag with the values from Docker Hub. If the repositories are private, run `docker login` first.

```powershell
$env:TRIAGE_IMAGE_PREFIX = 'your-dockerhub-username/'
$env:TRIAGE_IMAGE_TAG = 'sha-copy-the-tag-from-docker-hub'
docker compose pull
docker compose up --no-build -d
```

Open [the Docker frontend](http://localhost:8080). The dataset and PostgreSQL contents stay local.

## 🧪 Testing the API

Once the system is running and the API reports as healthy, you can interact with it via another terminal:

**Check Health:**
```bash
curl http://localhost:8000/health
```

**Predict a Ticket:**
```bash
curl -X POST http://localhost:8000/predict \
     -H "Content-Type: application/json" \
     -d '{"text":"I was charged twice for my subscription this month"}'
```
The response includes the predicted `queue`, `priority`, and `confidence`.

## 🛠️ Technology Stack
- **Language:** Python 3.11
- **Machine Learning:** `scikit-learn` (TF-IDF Vectorizer + Logistic Regression)
- **Web API:** `FastAPI`, `uvicorn`
- **Database:** PostgreSQL (for auditing/logging tickets)
- **Deployment:** Docker & Docker Compose
