BEGIN;
INSERT INTO categories (name)
VALUES ('Electrical'), ('IT & Network'), ('Furniture'), ('Plumbing'), ('Cooling & Ventilation'), ('General Maintenance')
ON CONFLICT DO NOTHING;

-- Bounds use the proposal's sample layout, with origin at the bottom left.
INSERT INTO buildings (name, x_min, y_min, x_max, y_max)
VALUES ('Academic Block', 103, 337, 399, 461),
       ('Labs', 460, 341, 689, 465),
       ('Library', 288, 83, 573, 204),
       ('Services', 770, 91, 900, 219)
ON CONFLICT DO NOTHING;
COMMIT;
