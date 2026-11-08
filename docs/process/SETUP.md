# Development Setup Guide

**Quick Start:** Get ShiokMart running locally in 10 minutes.

**Time to Complete:** ~15 minutes (first time) or ~5 minutes (repeat)

**Prerequisites:** 
- Python 3.10+ 
- MySQL 8.0+
- Git
- OpenAI API key (for agent features)

---

## 1. Clone and Navigate

```bash
# Clone repository (or navigate to existing clone)
git clone https://github.com/fde-sctp-aieng-PT-Cohort1/team5_shiokmart.git
cd team5_shiokmart

# Verify you're on main branch (latest code)
git branch
git pull origin main
```

---

## 2. Create Python Environment

```bash
# Using conda (recommended)
conda env create -f conda-env.yml
conda activate shiokmart

# OR using venv + pip
python -m venv venv
source venv/bin/activate  # or: venv\Scripts\activate on Windows
pip install -r requirements.txt  # if you have requirements.txt
```

**Verify:**
```bash
python --version  # Should be 3.10+
python -c "import langchain; print('✅ LangChain installed')"
```

---

## 3. Configure Environment

```bash
# Copy example .env file
cp .env.example .env

# Edit .env and add your secrets:
# - OPENAI_API_KEY=sk-...
# - MYSQL_HOST=localhost
# - MYSQL_USER=shiokmart_reader
# - MYSQL_PASSWORD=<password from setup_readonly_mysql.sql>
# - MYSQL_DATABASE=shiokmart
```

**Security Note:** `.env` is in `.gitignore` — never commit secrets!

---

## 4. Set Up MySQL Database

### Option A: Using Docker Compose (Recommended)

```bash
# Start MySQL in Docker
docker-compose up -d

# Verify it's running
docker-compose logs mysql

# Wait ~10 seconds for MySQL to be ready
```

### Option B: Local MySQL Installation

```bash
# On macOS (using Homebrew)
brew install mysql
brew services start mysql
mysql -u root -p  # Enter your password

# On Windows
# Download from mysql.com and run installer
# Or: choco install mysql (if using Chocolatey)
```

---

## 5. Initialize Database Schema

```bash
# Option A: If MySQL is in Docker
docker-compose exec mysql mysql -u root -p < scripts/setup/mysql_schema.sql

# Option B: If MySQL is local
mysql -u root -p < scripts/setup/mysql_schema.sql

# Option C: Manual (interactive)
mysql -u root -p
# Then paste contents of scripts/setup/mysql_schema.sql
```

**Verify:**
```bash
mysql -u root -p -e "USE shiokmart; SHOW TABLES;"
# Should show: orders, labels, refunds
```

---

## 6. Load Sample Data

```bash
# Initialize data layout (creates tables and loads sample data)
python scripts/setup/data_layout.py

# Verify data was loaded
mysql -u root -p -e "USE shiokmart; SELECT COUNT(*) FROM orders;"
```

---

## 7. Verify Imports Work

```bash
# Quick Python import check
python -c "
from shiokmart.config import settings
from shiokmart.data import get_orders
from shiokmart.intent import classify_intent
print('✅ All imports working!')
"
```

---

## 8. Run Tests (Optional but Recommended)

```bash
# Run unit tests (quick, ~5 sec)
pytest tests/unit/ -v

# Run integration tests (slower, requires MySQL, ~30 sec)
pytest tests/integration/ -v

# Run all tests
pytest tests/ -v
```

**Expected Result:** All tests should ✅ pass

---

## 9. Start the Application

```bash
# Terminal 1: Start Streamlit app
python -m streamlit run shiokmart/app.py

# Terminal 2: Check API is responding
curl http://localhost:5000/api/health
# Should return: {"status": "ok"}
```

**Access:**
- Streamlit UI: http://localhost:8501
- API: http://localhost:5000
- MySQL: localhost:3306

---

## 10. Verify Everything Works

### Checklist
- [ ] Python environment activated
- [ ] `.env` file configured
- [ ] MySQL running (Docker or local)
- [ ] Database schema initialized
- [ ] Sample data loaded
- [ ] Imports work (`pytest tests/unit/ -v` passes)
- [ ] Streamlit app starts without errors
- [ ] API responding to requests

### Test the Agent
1. Go to http://localhost:8501
2. Type: `What can you help me with?`
3. Agent should respond with available capabilities
4. Ask: `Show me orders for customer ID 001`
5. Should return actual order data (grounded in database)

**If something fails:**
- Check MySQL is running: `mysql -u root -p -e "SELECT 1;"`
- Check `.env` has correct credentials
- Check Python environment is activated: `which python` (Unix) or `where python` (Windows)
- Check logs: `python -m streamlit run shiokmart/app.py 2>&1` (shows errors)

---

## Common Issues & Fixes

### Issue: "ModuleNotFoundError: No module named 'shiokmart'"
**Fix:** Make sure you're in the project root and environment is activated
```bash
cd team5_shiokmart
conda activate shiokmart
python -c "from shiokmart.config import settings"
```

### Issue: "MySQL server has gone away"
**Fix:** MySQL isn't running
```bash
# If using Docker:
docker-compose ps  # Check if running
docker-compose up -d  # Start if not

# If using local MySQL:
mysql -u root -p -e "SELECT 1;"  # Check connection
```

### Issue: "OpenAI API key invalid"
**Fix:** Check `.env` file
```bash
cat .env | grep OPENAI_API_KEY
# Should show: OPENAI_API_KEY=sk-...
```

### Issue: Streamlit "Address already in use"
**Fix:** Port 8501 is taken
```bash
# Kill existing Streamlit process:
lsof -i :8501  # Find process ID
kill -9 <PID>  # Kill it

# Or start on different port:
python -m streamlit run shiokmart/app.py --server.port 8502
```

---

## Next Steps

1. **Understand Architecture:** Read [docs/architecture/ARCHITECTURE.md](../architecture/ARCHITECTURE.md)
2. **Development Standards:** Review [AGENTS.md](../../AGENTS.md)
3. **File Organization:** See [FILE_ORGANIZATION.md](../process/FILE_ORGANIZATION.md)
4. **Make Your First Change:** Create a new Python file and follow import conventions

---

## Help & Support

- **Questions about architecture?** → See [ARCHITECTURE.md](../architecture/ARCHITECTURE.md)
- **Questions about development standards?** → See [AGENTS.md](../../AGENTS.md)
- **Questions about data model?** → See [docs/data/er_diagram.md](../data/er_diagram.md)
- **Problem with setup?** → Check "Common Issues & Fixes" above
- **Still stuck?** → Ask in team Slack or open an issue

---

**Last Updated:** 2026-11-08  
**Version:** 0.1  
**Owner:** Team5 Development Team  
**Related:** [ARCHITECTURE.md](../architecture/ARCHITECTURE.md), [AGENTS.md](../../AGENTS.md), [docker-compose.yml](../../docker-compose.yml)
