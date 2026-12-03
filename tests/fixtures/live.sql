-- MySQL dump 10.13  Distrib 8.0.36, for Linux (x86_64)
--
-- Host: localhost    Database: wordpress
-- ------------------------------------------------------
/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
DROP TABLE IF EXISTS `wpx_options`;
CREATE TABLE `wpx_options` (
  `option_id` bigint(20) unsigned NOT NULL,
  `option_name` longtext,
  `option_value` longtext,
  `autoload` longtext,
  PRIMARY KEY (`option_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_options` WRITE;
INSERT INTO `wpx_options` VALUES ('101','siteurl','https://example.test','yes'),
('102','home','https://example.test','yes'),
('103','blogname','Example Live','yes'),
('104','widget_text','a:2:{i:2;a:2:{s:5:"title";s:5:"Café";s:4:"text";s:41:"Café hours at https://example.test/visit";}s:12:"_multiwidget";i:1;}','yes'),
('105','_transient_x','cached','no');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_posts`;
CREATE TABLE `wpx_posts` (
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
LOCK TABLES `wpx_posts` WRITE;
INSERT INTO `wpx_posts` VALUES ('10','1','<p>About our firm. Visit https://example.test/contact</p>','About','publish','about','page','2026-11-01 10:00:00','0'),
('11','1','<p>Contact us</p>','Contact','publish','contact','page','2026-11-20 09:00:00','0'),
('20','2','<p>New page</p>','New Live Page','publish','new-live-page','page','2026-11-10 09:00:00','0'),
('21','1','','hero','inherit','hero','attachment','2026-11-10 09:00:00','20'),
('30','1','<p>draft</p>','Other','publish','other','post','2026-11-03 09:00:00','0'),
('31','1','<p>rev</p>','About','inherit','10-revision-v1','revision','2026-11-05 09:00:00','10'),
('40','1','a:4:{s:4:"type";s:11:"post_object";s:4:"name";s:9:"hero_link";s:9:"post_type";a:1:{i:0;s:4:"page";}s:13:"return_format";s:2:"id";}','Hero Link','publish','field_abc','acf-field','2026-11-04 09:00:00','0');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_postmeta`;
CREATE TABLE `wpx_postmeta` (
  `meta_id` bigint(20) unsigned NOT NULL,
  `post_id` longtext,
  `meta_key` longtext,
  `meta_value` longtext,
  PRIMARY KEY (`meta_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_postmeta` WRITE;
INSERT INTO `wpx_postmeta` VALUES ('101','10','_edit_last','1'),
('102','20','_thumbnail_id','21'),
('103','20','hero_link','10'),
('104','20','_hero_link','field_abc'),
('105','21','_wp_attached_file','2026/11/hero.jpg');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_terms`;
CREATE TABLE `wpx_terms` (
  `term_id` bigint(20) unsigned NOT NULL,
  `name` longtext,
  `slug` longtext,
  PRIMARY KEY (`term_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_terms` WRITE;
INSERT INTO `wpx_terms` VALUES ('5','Uncategorized','uncategorized'),
('6','Services','services');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_term_taxonomy`;
CREATE TABLE `wpx_term_taxonomy` (
  `term_taxonomy_id` bigint(20) unsigned NOT NULL,
  `term_id` longtext,
  `taxonomy` longtext,
  PRIMARY KEY (`term_taxonomy_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_term_taxonomy` WRITE;
INSERT INTO `wpx_term_taxonomy` VALUES ('7','5','category'),
('8','6','category');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_term_relationships`;
CREATE TABLE `wpx_term_relationships` (
  `object_id` bigint(20) unsigned NOT NULL,
  `term_taxonomy_id` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`object_id`,`term_taxonomy_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_term_relationships` WRITE;
INSERT INTO `wpx_term_relationships` VALUES ('10','7'),
('20','8');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_users`;
CREATE TABLE `wpx_users` (
  `ID` bigint(20) unsigned NOT NULL,
  `user_login` longtext,
  `user_email` longtext,
  PRIMARY KEY (`ID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_users` WRITE;
INSERT INTO `wpx_users` VALUES ('1','admin','admin@example.test'),
('2','bob','bob@example.test');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_usermeta`;
CREATE TABLE `wpx_usermeta` (
  `umeta_id` bigint(20) unsigned NOT NULL,
  `user_id` longtext,
  `meta_key` longtext,
  `meta_value` longtext,
  PRIMARY KEY (`umeta_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_usermeta` WRITE;
INSERT INTO `wpx_usermeta` VALUES ('101','1','wpx_capabilities','a:1:{s:13:"administrator";b:1;}'),
('102','2','wpx_capabilities','a:1:{s:10:"subscriber";b:1;}');
UNLOCK TABLES;

DROP TABLE IF EXISTS `wpx_gf_entry`;
CREATE TABLE `wpx_gf_entry` (
  `id` bigint(20) unsigned NOT NULL,
  `form_id` longtext,
  `date_created` longtext,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
LOCK TABLES `wpx_gf_entry` WRITE;
INSERT INTO `wpx_gf_entry` VALUES ('5','1','2026-11-15 12:00:00');
UNLOCK TABLES;

/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
-- Dump completed
