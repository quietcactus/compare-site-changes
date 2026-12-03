-- MySQL dump 10.13  Distrib 8.0.36, for Linux (x86_64)
--
-- Host: localhost    Database: wordpress
-- ------------------------------------------------------
/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
DROP TABLE IF EXISTS `wp_options`;
CREATE TABLE `wp_options` (
  `option_id` bigint(20) unsigned NOT NULL,
  `option_name` longtext,
  `option_value` longtext,
  `autoload` longtext,
  PRIMARY KEY (`option_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_options` WRITE;
INSERT INTO `wp_options` VALUES ('1','siteurl','https://staging.example.test','yes'),
('2','home','https://staging.example.test','yes'),
('3','blogname','Example Staging','yes'),
('4','widget_text','a:2:{i:2;a:2:{s:5:"title";s:5:"Café";s:4:"text";s:49:"Café hours at https://staging.example.test/visit";}s:12:"_multiwidget";i:1;}','yes');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_posts`;
CREATE TABLE `wp_posts` (
  `ID` bigint(20) unsigned NOT NULL,
  `post_author` longtext,
  `post_content` longtext,
  `post_title` longtext,
  `post_status` longtext,
  `post_name` longtext,
  `post_type` longtext,
  `post_modified` longtext,
  `post_parent` longtext,
  PRIMARY KEY (`ID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_posts` WRITE;
INSERT INTO `wp_posts` VALUES ('10','1','<p>About us at https://staging.example.test/contact</p>','About','publish','about','page','2026-11-01 10:00:00','0'),
('11','1','<p>Contact us</p>','Contact','publish','contact','page','2026-11-02 09:00:00','0'),
('30','1','<p>draft</p>','Staging Draft','draft','staging-draft','page','2026-11-03 09:00:00','0'),
('40','1','a:4:{s:4:"type";s:11:"post_object";s:4:"name";s:9:"hero_link";s:9:"post_type";a:1:{i:0;s:4:"page";}s:13:"return_format";s:2:"id";}','Hero Link','publish','field_abc','acf-field','2026-11-04 09:00:00','0');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_postmeta`;
CREATE TABLE `wp_postmeta` (
  `meta_id` bigint(20) unsigned NOT NULL,
  `post_id` longtext,
  `meta_key` longtext,
  `meta_value` longtext,
  PRIMARY KEY (`meta_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_postmeta` WRITE;
INSERT INTO `wp_postmeta` VALUES ('1','10','_edit_last','1');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_terms`;
CREATE TABLE `wp_terms` (
  `term_id` bigint(20) unsigned NOT NULL,
  `name` longtext,
  `slug` longtext,
  PRIMARY KEY (`term_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_terms` WRITE;
INSERT INTO `wp_terms` VALUES ('1','Uncategorized','uncategorized');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_term_taxonomy`;
CREATE TABLE `wp_term_taxonomy` (
  `term_taxonomy_id` bigint(20) unsigned NOT NULL,
  `term_id` longtext,
  `taxonomy` longtext,
  PRIMARY KEY (`term_taxonomy_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_term_taxonomy` WRITE;
INSERT INTO `wp_term_taxonomy` VALUES ('1','1','category');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_term_relationships`;
CREATE TABLE `wp_term_relationships` (
  `object_id` bigint(20) unsigned NOT NULL,
  `term_taxonomy_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`object_id`,`term_taxonomy_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_term_relationships` WRITE;
INSERT INTO `wp_term_relationships` VALUES ('10','1');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_users`;
CREATE TABLE `wp_users` (
  `ID` bigint(20) unsigned NOT NULL,
  `user_login` longtext,
  `user_email` longtext,
  PRIMARY KEY (`ID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_users` WRITE;
INSERT INTO `wp_users` VALUES ('1','admin','admin@example.test');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_usermeta`;
CREATE TABLE `wp_usermeta` (
  `umeta_id` bigint(20) unsigned NOT NULL,
  `user_id` longtext,
  `meta_key` longtext,
  `meta_value` longtext,
  PRIMARY KEY (`umeta_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wp_usermeta` WRITE;
INSERT INTO `wp_usermeta` VALUES ('1','1','wp_capabilities','a:1:{s:13:"administrator";b:1;}');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wp_gf_entry`;
CREATE TABLE `wp_gf_entry` (
  `id` bigint(20) unsigned NOT NULL,
  `form_id` longtext,
  `date_created` longtext,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
-- Dump completed
