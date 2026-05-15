# Aegis OS - Setup Script
# Run this to set up the Jarvis environment

# Create virtual environment
python -m venv venv

# Activate (Windows)
# venv\Scripts\activate

# Activate (Linux/Mac)
# source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

echo ""
echo "Setup complete! To start using Jarvis:"
echo ""
echo "  1. Activate the virtual environment:"
echo "     Windows: venv\\Scripts\\activate"
echo "     Mac/Linux: source venv/bin/activate"
echo ""
echo "  2. Index a directory:"
echo "     python -m jarvis index ~/Documents"
echo ""
echo "  3. Ask questions about your code:"
echo "     python -m jarvis ask \"what projects are in my documents\""
echo ""
echo "  4. Add scheduled tasks:"
echo "     python -m jarvis task add my-task \"echo hello\" --schedule daily"