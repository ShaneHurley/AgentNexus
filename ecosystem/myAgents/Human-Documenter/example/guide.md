# How many questions can a worker take?

Say a worker asks for five questions and we have two left. It gets two. Give it ten to work with and it still only gets three. That’s the most we let one worker take at a time.

```python
reserve_questions(5, 2)   # 2
reserve_questions(5, 10)  # 3
reserve_questions(5, 0)   # 0
```

## Who updates the count?

The caller does. If two workers both read the same two questions before either one subtracts its share, they can both walk away with two. Hold the queue lock while you read the count, call the function and subtract what it returns.

## What happens with a bad count?

A negative request or remaining count raises `ValueError("Counts cannot be negative")`. We check that first, so `reserve_questions(-1, 0)` still raises an error even though the queue is empty.

See `queue_policy.py:4-14`.
