CREATE DATABASE IF NOT EXISTS ecommerce_db;
USE ecommerce_db;

CREATE TABLE `User` (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(100) NOT NULL UNIQUE,
    password VARCHAR(255) NOT NULL,
    phone_number VARCHAR(20),
    user_role ENUM('Buyer', 'Seller', 'Administrator') NOT NULL
);

CREATE TABLE Buyer (
    buyer_id INT PRIMARY KEY,
    shipping_address TEXT NOT NULL,
    FOREIGN KEY (buyer_id) REFERENCES `User`(user_id) ON DELETE CASCADE
);

CREATE TABLE Seller (
    seller_id INT PRIMARY KEY,
    store_name VARCHAR(100) NOT NULL,
    bank_account_number VARCHAR(50) NOT NULL,
    FOREIGN KEY (seller_id) REFERENCES `User`(user_id) ON DELETE CASCADE
);

CREATE TABLE Administrator (
    admin_id INT PRIMARY KEY,
    FOREIGN KEY (admin_id) REFERENCES `User`(user_id) ON DELETE CASCADE
);

CREATE TABLE Category (
    category_id INT AUTO_INCREMENT PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE Product (
    product_id INT AUTO_INCREMENT PRIMARY KEY,
    seller_id INT NOT NULL,
    category_id INT NOT NULL,
    approved_by INT NULL,
    product_name VARCHAR(150) NOT NULL,
    description TEXT,
    price DECIMAL(10, 2) NOT NULL,
    stock_quantity INT NOT NULL DEFAULT 0,
    approval_status ENUM('Pending', 'Approved', 'Rejected') DEFAULT 'Pending',
    FOREIGN KEY (seller_id) REFERENCES Seller(seller_id),
    FOREIGN KEY (category_id) REFERENCES Category(category_id),
    FOREIGN KEY (approved_by) REFERENCES Administrator(admin_id)
);

CREATE TABLE `Order` (
    order_id INT AUTO_INCREMENT PRIMARY KEY,
    buyer_id INT NOT NULL,
    seller_id INT NOT NULL,
    order_date DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (buyer_id) REFERENCES Buyer(buyer_id),
    FOREIGN KEY (seller_id) REFERENCES Seller(seller_id)
);

CREATE TABLE Order_item (
    order_id INT,
    product_id INT,
    quantity INT NOT NULL,
    unit_price_at_purchase DECIMAL(10, 2) NOT NULL,
    PRIMARY KEY (order_id, product_id),
    FOREIGN KEY (order_id) REFERENCES `Order`(order_id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES Product(product_id)
);

CREATE TABLE Payment (
    payment_id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    payment_method VARCHAR(50) NOT NULL,
    amount_paid DECIMAL(10, 2) NOT NULL,
    payment_status ENUM('Pending', 'Completed', 'Failed') DEFAULT 'Pending',
    FOREIGN KEY (order_id) REFERENCES `Order`(order_id)
);

CREATE TABLE Shipment (
    shipping_id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL UNIQUE,
    tracking_number VARCHAR(100),
    shipping_address TEXT NOT NULL,
    shipping_status ENUM('Preparing', 'Shipped', 'Delivered') DEFAULT 'Preparing',
    FOREIGN KEY (order_id) REFERENCES `Order`(order_id)
);