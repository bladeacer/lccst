# Model Ranking

Total runs: 1

> Ranked from best to worst by composite score. The bounded 0-100 composite score weights guided robustness (75%), ART economy (15%), and FCT economy (10%). Plain quality is informational, and passing tests is an inclusion gate.

| Rank | Agent-Model | Skill Version | Harness Version | Avg Guided | Avg Plain | Pass Rate | FCT Plain | FCT Guided | FCT Overhead | ART Plain | ART Guided | ART Overhead | Composite | Verdict |
| ---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `my-endpoint-kilo2-glm-5.3-flash` | v4.11.0 | v0.0.0-v2-393 | 92/100 | 78/100 | 2/2 | 3,703 | 3,615 | -2% | 351,220 | 1,551,326 | +342% | 82.0 | Best overall |
