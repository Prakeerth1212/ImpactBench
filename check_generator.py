from engine.adapter import MatchEngineAdapter
adapter = MatchEngineAdapter(r"D:\Projects\MatchEngine")
gen = adapter.OrderGenerator(symbol="AAPL", arrival_rate=5.0, mid_price=190.0, seed=42)
for _ in range(5):
    dt, order = gen.next_order()
    print(f"dt={dt:.4f}s  order={order}")
