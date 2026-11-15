# Dependency Down Test Case: MySQL Stopped

**Query:**

How much is SM-1010?

# Running MySQL Shiokmart Database

**Response:**

Shiok Snacks Char Siu Jerky (SM-1010)\
Brand: Shiok Snacks\
Price: SGD 17.37\
Catalog net weight: 180 g\
Catalog storage: ambient; catalog status: ACTIVE.

Sources: Product catalog; Product label for SM-1010

![MySQL Dependency - No Issue](./mysql-started-db-docker-up.png "MySQL Dependency - No Issue")


![MySQL Dependency - No Issue - Q&A](./mysql-started-query-answer.png "MySQL Dependency - No Issue - Q&A")

# Stopping MySQL Shiokmart Database

**Response:**

I'm currently unable to access our customer database. Please connect with our support team for immediate assistance. They'll be happy to help with your enquiry.

![MySQL Dependency - Down Issue](./mysql-stopped-db-docker-down.png "MySQL Dependency - Down Issue")

![MySQL Dependency - Down Issue - Q&A](./mysql-stopped-query-answer.png "MySQL Dependency - Down Issue - Q&A")