package repository

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"math/big"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/ileri-circo/loreon-pay/catalog/config"
)

// These tests use temporary certificates and files; they do not connect to RDS.
func TestMySQLConfigVerifiesRDSCertificate(t *testing.T) {
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	ca := &x509.Certificate{
		SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "Test CA"},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(time.Hour),
		IsCA: true, BasicConstraintsValid: true, KeyUsage: x509.KeyUsageCertSign,
	}
	caDER, err := x509.CreateCertificate(rand.Reader, ca, ca, &key.PublicKey, key)
	if err != nil {
		t.Fatal(err)
	}
	caCert, err := x509.ParseCertificate(caDER)
	if err != nil {
		t.Fatal(err)
	}

	host := "catalog.example.rds.amazonaws.com"
	leaf := &x509.Certificate{
		SerialNumber: big.NewInt(2), DNSNames: []string{host},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(time.Hour),
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
	}
	leafDER, err := x509.CreateCertificate(rand.Reader, leaf, caCert, &key.PublicKey, key)
	if err != nil {
		t.Fatal(err)
	}
	serverCert, err := x509.ParseCertificate(leafDER)
	if err != nil {
		t.Fatal(err)
	}

	dir := t.TempDir()
	caFile := filepath.Join(dir, "ca.pem")
	passwordFile := filepath.Join(dir, "password")
	if err := os.WriteFile(caFile, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: caDER}), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(passwordFile, []byte("example-password"), 0600); err != nil {
		t.Fatal(err)
	}

	connection, err := mysqlConfig(config.DatabaseConfiguration{
		Endpoint: host + ":3306", User: "catalog_user", Name: "catalogdb",
		PasswordFile: passwordFile, TLSCAFile: caFile, ConnectTimeout: 5,
	})
	if err != nil {
		t.Fatal(err)
	}
	if connection.Passwd != "example-password" || connection.TLS == nil ||
		connection.TLS.ServerName != host || connection.TLS.InsecureSkipVerify ||
		connection.TLS.MinVersion != tls.VersionTLS12 {
		t.Fatal("incorrect password or TLS settings")
	}
	// Accept the trusted certificate only for its expected database hostname.
	opts := x509.VerifyOptions{Roots: connection.TLS.RootCAs, DNSName: connection.TLS.ServerName}
	if _, err := serverCert.Verify(opts); err != nil {
		t.Fatalf("valid server certificate was rejected: %v", err)
	}
	opts.DNSName = "different.example.rds.amazonaws.com"
	if _, err := serverCert.Verify(opts); err == nil {
		t.Fatal("certificate for a different host was accepted")
	}
	opts.DNSName, opts.Roots = host, x509.NewCertPool()
	if _, err := serverCert.Verify(opts); err == nil {
		t.Fatal("certificate from an untrusted CA was accepted")
	}
}

// Invalid CA or credential files must stop configuration instead of being ignored.
func TestMySQLConfigRejectsInvalidSecretAndCAFiles(t *testing.T) {
	dir := t.TempDir()
	badCA := filepath.Join(dir, "bad-ca.pem")
	emptyPassword := filepath.Join(dir, "empty-password")
	if err := os.WriteFile(badCA, []byte("not a certificate"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(emptyPassword, nil, 0600); err != nil {
		t.Fatal(err)
	}
	for _, cfg := range []config.DatabaseConfiguration{
		{Endpoint: "db.example:3306", TLSCAFile: badCA},
		{Endpoint: "db.example", TLSCAFile: badCA},
		{PasswordFile: emptyPassword},
		{Password: "direct", PasswordFile: emptyPassword},
	} {
		if _, err := mysqlConfig(cfg); err == nil {
			t.Fatal("invalid catalog connection configuration was accepted")
		}
	}
}
