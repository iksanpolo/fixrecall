set -eu
cd "$(dirname "$0")"
for f in train.csv test.csv; do
 if [ ! -f "$f" ]; then curl -fsSL "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data/$f" -o "$f"; fi
done
sha256sum -c hashes
python replay.py > replay.new
diff -u replay.txt replay.new
OPENBLAS_NUM_THREADS=1 python bench.py > results.new
diff -u results.txt results.new
echo PASS
