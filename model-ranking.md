# Model Ranking

Total runs: 5

> Ranked from best to worst by composite score within each subproject matrix. The bounded 0-100 composite score weights guided robustness (75%), ART economy (15%), and FCT economy (10%). Plain quality is informational, and passing tests is an inclusion gate.

## 3-Project Matrix

| Rank | Agent-Model | Skill Version | Harness Version | Avg Guided | Avg Plain | Pass Rate | FCT Plain | FCT Guided | FCT Overhead | ART Plain | ART Guided | ART Overhead | Composite | Verdict |
| ---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `opencode-opencode-glm-5.3-flash-free` | v4.8.0 | v2.2.7 | 94/100 | 83/100 | 3/3 | 4,123 | 4,499 | +9% | 852,202 | 548,822 | -36% | 94.9 | Best overall |
| 2 | `opencode-opencode-deepseek-v4.1-flash-free` | v4.7.0 | v2.2.1 | 93/100 | 75/100 | 3/3 | 4,229 | 4,663 | +10% | 1,221,313 | 1,154,830 | -5% | 93.8 | Strong contender |
| 3 | `opencode-opencode-hy4-flash-free` | v4.8.0 | v2.3.0 | 94/100 | 86/100 | 3/3 | 3,602 | 3,931 | +9% | 1,155,019 | 1,470,357 | +27% | 91.7 | Strong contender |
| 4 | `opencode-opencode-mimo-v2.6-flash-free` | v4.7.0 | v2.2.1 | 91/100 | 80/100 | 3/3 | 4,497 | 5,851 | +30% | 418,134 | 1,677,668 | +301% | 79.9 | Promising |

## 2-Project Matrix

| Rank | Agent-Model | Skill Version | Harness Version | Avg Guided | Avg Plain | Pass Rate | FCT Plain | FCT Guided | FCT Overhead | ART Plain | ART Guided | ART Overhead | Composite | Verdict |
| ---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `my-endpoint-kilo2-glm-5.3-flash` | v4.11.0 | v0.0.0-v2-393 | 92/100 | 78/100 | 2/2 | 3,703 | 3,615 | -2% | 351,220 | 1,551,326 | +342% | 82.0 | Best overall |
