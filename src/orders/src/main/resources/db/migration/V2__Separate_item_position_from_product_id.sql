ALTER TABLE order_items ADD COLUMN item_index INTEGER;

UPDATE order_items
SET item_index = (
    SELECT COUNT(*)
    FROM order_items preceding_item
    WHERE preceding_item.order_id = order_items.order_id
      AND preceding_item.product_id < order_items.product_id
);

ALTER TABLE order_items ALTER COLUMN item_index SET NOT NULL;
