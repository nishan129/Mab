# Cricket exchange matching rules

Prices use Decimal odds. A BACK limit at B crosses a LAY limit at L when L >= B.
The crossing fill executes at the resting order's price (maker price). The matched
size is always the backer's stake. Resting orders are ranked by best price, then
earliest creation time, then lowest order id. Equal-price fills can be partial.

When a BACK order is the taker, it can match a resting LAY at or above its limit.
Example: India BACK taker limit 1.90 meets a resting India LAY at 1.95; the fill
executes at 1.95. The BACK receives the better price.

When a LAY order is the taker, it can match a resting BACK at or below its limit.
Example: India LAY taker limit 2.00 meets a resting India BACK at 1.90; the fill
executes at 1.90. The LAY liability is recalculated at 1.90 and the excess reserve
for the taker's 2.00 limit is refunded.

Self-matching orders are skipped and remain in the book. FILL_OR_KILL produces no
fills unless the entire taker remainder can fill. IMMEDIATE_OR_CANCEL fills what
is available and cancels the remainder. GTC rests any unmatched remainder.
