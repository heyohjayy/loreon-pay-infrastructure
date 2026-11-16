package repository

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"database/sql"
	"fmt"
	"net"
	"os"
	"time"

	mysqldriver "github.com/go-sql-driver/mysql"
	"github.com/ileri-circo/loreon-pay/catalog/config"
	"github.com/ileri-circo/loreon-pay/catalog/model"
	gormmysql "gorm.io/driver/mysql"
	"gorm.io/driver/sqlite"
	"gorm.io/gorm"
	"gorm.io/plugin/opentelemetry/tracing"
)

type Database struct {
	DB *gorm.DB
}

type CatalogRepository interface {
	GetProducts(tags []string, order string, pageNum, pageSize int, ctx context.Context) ([]model.Product, error)
	CountProducts(tags []string, ctx context.Context) (int, error)
	GetProduct(id string, ctx context.Context) (*model.Product, error)
	GetTags(ctx context.Context) ([]model.Tag, error)
}

// mysqlConfig keeps credentials out of connection strings and enables verified
// TLS when a CA bundle is configured. Local setups without a bundle keep their
// existing behavior; the RDS deployment must provide the CA file.
func mysqlConfig(config config.DatabaseConfiguration) (*mysqldriver.Config, error) {
	password := config.Password
	if config.PasswordFile != "" {
		if password != "" {
			return nil, fmt.Errorf("configure either the catalog password or its file, not both")
		}
		value, err := os.ReadFile(config.PasswordFile)
		if err != nil {
			return nil, fmt.Errorf("read catalog password file: %w", err)
		}
		if len(value) == 0 {
			return nil, fmt.Errorf("catalog password file is empty")
		}
		password = string(value)
	}

	connection := mysqldriver.NewConfig()
	connection.User = config.User
	connection.Passwd = password
	connection.Net = "tcp"
	connection.Addr = config.Endpoint
	connection.DBName = config.Name
	connection.Params = map[string]string{"charset": "utf8mb4"}
	connection.ParseTime = true
	connection.Loc = time.Local
	connection.Timeout = time.Duration(config.ConnectTimeout) * time.Second

	if config.TLSCAFile != "" {
		host, _, err := net.SplitHostPort(config.Endpoint)
		if err != nil || host == "" {
			return nil, fmt.Errorf("catalog TLS endpoint must include a hostname and port")
		}
		bundle, err := os.ReadFile(config.TLSCAFile)
		if err != nil {
			return nil, fmt.Errorf("read catalog TLS CA file: %w", err)
		}
		roots := x509.NewCertPool()
		if !roots.AppendCertsFromPEM(bundle) {
			return nil, fmt.Errorf("catalog TLS CA file contains no valid certificates")
		}
		connection.TLS = &tls.Config{
			RootCAs:    roots,
			ServerName: host,
			MinVersion: tls.VersionTLS12,
		}
	}

	return connection, nil
}

func createMySQLDatabase(config config.DatabaseConfiguration) (*gorm.DB, error) {
	connection, err := mysqlConfig(config)
	if err != nil {
		return nil, err
	}
	connector, err := mysqldriver.NewConnector(connection)
	if err != nil {
		return nil, err
	}
	sqlDB := sql.OpenDB(connector)
	db, err := gorm.Open(gormmysql.New(gormmysql.Config{Conn: sqlDB}), &gorm.Config{})
	if err != nil {
		_ = sqlDB.Close()
	}
	return db, err
}

func NewRepository(config config.DatabaseConfiguration) (CatalogRepository, error) {
	var db *gorm.DB
	var err error

	if config.Type == "mysql" {
		fmt.Printf("Using mysql database %s\n", config.Endpoint)
		db, err = createMySQLDatabase(config)
	} else {
		fmt.Println("Using in-memory database")
		db, err = gorm.Open(sqlite.Open("file::memory:?cache=shared"), &gorm.Config{})
	}

	if err != nil {
		return nil, fmt.Errorf("connect catalog database: %w", err)
	}

	if err := db.Use(tracing.NewPlugin(tracing.WithoutMetrics())); err != nil {
		panic(err)
	}

	fmt.Println("Running database migration...")

	// Migrate the schema
	db.AutoMigrate(&model.Product{})

	fmt.Println("Database migration complete")

	products, err := LoadProductData()
	if err != nil {
		fmt.Printf("Error: %v\n", err)
		return nil, err
	}

	tags, err := LoadProductTagData()
	if err != nil {
		fmt.Printf("Error: %v\n", err)
		return nil, err
	}

	tagMap := make(map[string]model.Tag)

	for _, tag := range tags {
		tagEntity := model.Tag{Name: tag.Name, DisplayName: tag.DisplayName}
		db.Save(tagEntity)

		tagMap[tag.Name] = tagEntity
	}

	for _, product := range products {
		var result model.Product
		r := db.
			Where("id = ?", product.ID).
			Limit(1).
			Find(&result)

		if r.RowsAffected > 0 {
			continue
		}

		productTags := []model.Tag{}
		for _, tag := range product.Tags {
			productTags = append(productTags, tagMap[tag])
		}

		db.Create(&model.Product{
			ID:          product.ID,
			Name:        product.Name,
			Description: product.Description,
			Price:       product.Price,
			Tags:        productTags,
		})
	}

	return &Database{
		DB: db,
	}, nil
}

func (db *Database) GetProducts(tags []string, order string, pageNum, pageSize int, ctx context.Context) ([]model.Product, error) {
	products := []model.Product{}

	query := db.DB.Preload("Tags")

	// Apply tags filter if provided
	if len(tags) > 0 {
		query = query.Joins("JOIN product_tags ON product_tags.product_id = products.id").
			Joins("JOIN tags ON tags.name = product_tags.tag_name").
			Where("tags.name IN ?", tags).
			Group("products.id")
	}

	// Apply ordering
	switch order {
	case "price_asc":
		query = query.Order("price asc")
	case "price_desc":
		query = query.Order("price desc")
	default:
		query = query.Order("products.name asc") // default ordering
	}

	// Apply pagination
	offset := (pageNum - 1) * pageSize
	query = query.Offset(offset).Limit(pageSize)

	// Execute the query
	err := query.WithContext(ctx).Find(&products).Error
	if err != nil {
		return nil, err
	}

	return products, err
}

func (db *Database) GetProduct(id string, ctx context.Context) (*model.Product, error) {
	product := model.Product{}

	err := db.DB.WithContext(ctx).
		Preload("Tags").
		Where("id = ?", id).
		First(&product).Error

	if err != nil {
		return nil, err
	}

	return &product, err
}

func (db *Database) CountProducts(tags []string, ctx context.Context) (int, error) {
	var count int64

	query := db.DB.WithContext(ctx).Model(&model.Product{})

	// Apply tags filter if provided
	if len(tags) > 0 {
		query = query.Joins("JOIN product_tags ON product_tags.product_id = products.id").
			Joins("JOIN tags ON tags.name = product_tags.tag_name").
			Where("tags.name IN ?", tags).
			Group("products.id")
	}

	err := query.Count(&count).Error
	if err != nil {
		return 0, err
	}

	return int(count), nil
}

func (db *Database) GetTags(ctx context.Context) ([]model.Tag, error) {
	tags := []model.Tag{}

	err := db.DB.WithContext(ctx).
		Model(&model.Tag{}).
		Order("display_name asc"). // Order by display name alphabetically
		Find(&tags).Error

	if err != nil {
		return nil, fmt.Errorf("failed to fetch tags: %w", err)
	}

	return tags, err
}
