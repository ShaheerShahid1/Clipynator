"""Fixed 6-word sample used by the captions-before fixtures (short words: the line-fit never shrinks them)."""
SAMPLE=[{'start':.3+i*.45,'end':.7+i*.45,'text':w} for i,w in enumerate('Go on it is so fun'.split())]
