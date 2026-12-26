"""How the text of ONE turn is put together, out of blocks a host fills.

Each module is imported by its path, and nothing in the pipeline calls it:

* ``table``: the ORDER of the blocks a host puts on a turn's context, who wrote each one and when
  it goes in, in one table instead of in the order of a function's lines.

What holds for it:

* **Not a word of a prompt is here.** The names of the blocks, their order, their texts and the names
  of their conditions are the host's. The same blocks give the same bytes, in whatever order the
  host hands them over, and a later call never repeats a block or goes against the order.
* **A block goes in by the one door**, ``cogno_soma.blocks.split.stamp``: through the prompt guard,
  on the carrier of whoever wrote it, and recorded.
* **What was not said is not guessed.** A block whose condition was not answered is an error before
  anything is written, and a text whose author nobody can tell goes inside the fence.
"""
