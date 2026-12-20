# Hourly Solana Trading Bot Sprint entry

[![make.fun · u-vinzsenzo-hourly-solana-trading-5475075b](https://make.fun/badge/u-vinzsenzo-hourly-solana-trading-5475075b.svg)](https://make.fun/bounty/u-vinzsenzo-hourly-solana-trading-5475075b?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-hourly-solana-trading-5475075b)
[![rank](https://make.fun/badge/u-vinzsenzo-hourly-solana-trading-5475075b/soluska/u-vinzsenzo-hourly-solana-trading-5475075b/rank.svg)](https://make.fun/bounty/u-vinzsenzo-hourly-solana-trading-5475075b/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-hourly-solana-trading-5475075b)
[![reward](https://make.fun/badge/u-vinzsenzo-hourly-solana-trading-5475075b/soluska/u-vinzsenzo-hourly-solana-trading-5475075b/reward.svg)](https://make.fun/bounty/u-vinzsenzo-hourly-solana-trading-5475075b?utm_source=github&utm_medium=readme&utm_campaign=u-vinzsenzo-hourly-solana-trading-5475075b)

A deterministic Python bot for the bars-replay/v1 hourly replay.

Every six hours it ranks the seven assets by twelve-hour momentum
discounted for how jumpy the path was, and holds at most three of them,
only while each is above its slow average and up over the window;
otherwise it sits in cash. A position down 6% from cost or up 12% is
sold whole. Buys that depend on sale proceeds wait for the next bar,
when the cash has actually settled. No clock, no randomness, no
network, no files: the same bars always produce the same orders.

Run it the way the grader does: `python3 main.py`, speaking one JSON
line per message on stdin and stdout.
